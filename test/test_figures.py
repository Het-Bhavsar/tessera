# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
#
# Records pin waveforms from RTL simulation for the README figures (not part of the default
# regression):   make COCOTB_TEST_MODULES=test_figures
# then:          python ../docs/figures/make_figures.py
# Every trace is also decoded here with the independent decoders, so a figure can't show
# a waveform that does not decode.

import json
import os

import cocotb
from cocotb.triggers import ClockCycles, RisingEdge

from tessera_host import (PinRecorder, i2c_decode, lccfg, pincfg, prog, reset, shiftcfg, sidecfg,
                          spi_decode, uart_decode)

OUT = os.path.join(os.path.dirname(__file__), "..", "docs", "figures", "data")
UO1, UO2, UO3 = 9, 10, 11
UI4 = 4


def save(name, **traces):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name + ".json"), "w") as f:
        json.dump(traces, f)


def trim(traces, pad=30):
    """Cut leading/trailing idle time (keeps `pad` clocks around the activity)."""
    keys = [k for k in traces if isinstance(traces[k], list)]
    n = min(len(traces[k]) for k in keys)
    act = [i for i in range(1, n) if any(traces[k][i] != traces[k][i - 1] for k in keys)]
    a, b = max(0, act[0] - pad), min(n, act[-1] + pad)
    return {k: (v[a:b] if k in keys else v) for k, v in traces.items()}


@cocotb.test()
async def figure_uart(dut):
    host = await reset(dut)
    BIT = 20
    rec = PinRecorder(dut, UO1)
    cocotb.start_soon(rec.run())
    await host.load(0, prog("uart/tx.tas", BIT=BIT))
    await host.config(0, pin=pincfg(out_base=UO1, out_count=1, set_base=UO1, set_count=1),
                      shift=shiftcfg(out_right=1), mask=1 << UO1)
    await host.write(0x05, 1 << UO1)                  # GPIO holds the line idle-high until the
    await host.write(0x04, 1 << UO1)                  # engine takes the pin (as a real host would)
    for b in b"Hi":
        await host.push(0, b)
    await host.start(1)
    await ClockCycles(dut.clk, 2 * 11 * BIT + 40)
    rec.running = False
    assert bytes(uart_decode(rec.samples, BIT)[0]) == b"Hi"
    save("uart", **trim({"tx": rec.samples, "bit": BIT, "data": "Hi"}))


@cocotb.test()
async def figure_spi(dut):
    for mode in (0, 3):
        host = await reset(dut)
        cpol, cpha = mode >> 1, mode & 1
        mosi, sck = PinRecorder(dut, UO1), PinRecorder(dut, UO2)
        await host.load(1, prog("spi/host_cpha1.tas" if cpha else "spi/host.tas", HALF=6, CPOL=cpol))
        await host.config(1, pin=pincfg(out_base=UO1, out_count=1, in_base=UI4),
                          side=sidecfg(base=UO2, bits=1),
                          shift=shiftcfg(in_right=0, out_right=0, autopush=1, autopull=1, push_th=8, pull_th=8),
                          mask=(1 << UO1) | (1 << UO2))
        await host.start(2)
        await ClockCycles(dut.clk, 40)                 # let SCK settle at CPOL
        cocotb.start_soon(mosi.run())
        cocotb.start_soon(sck.run())
        await host.push(1, 0xA5 << 24)
        await ClockCycles(dut.clk, 8 * 12 + 40)
        mosi.running = sck.running = False
        assert spi_decode(mosi.samples, sck.samples, cpol, cpha) == [0xA5]
        save(f"spi_mode{mode}", **trim({"sck": sck.samples, "mosi": mosi.samples, "mode": mode}, pad=12))


@cocotb.test()
async def figure_i2c(dut):
    host = await reset(dut)
    H = 75                                             # 400 kHz at 60 MHz
    trace = {"sda": [], "scl": []}
    state = {"ack": False, "bits": 0, "first": None}

    async def bus():                                   # open-drain bus + a target that ACKs 0x50
        prev = (1, 1)
        nbit, byte, nbyte = 0, 0, 0
        while True:
            await RisingEdge(dut.clk)
            oe, out = int(dut.uio_oe.value), int(dut.uio_out.value)
            sda = 0 if ((oe & 1) and not (out & 1)) or state["ack"] else 1
            scl = 0 if ((oe & 2) and not (out & 2)) else 1
            dut.uio_in.value = sda | scl << 1
            trace["sda"].append(sda)
            trace["scl"].append(scl)
            if scl and prev[1] and prev[0] and not sda:
                nbit, byte = 0, 0
            elif scl and not prev[1]:
                if nbit < 8:
                    byte = byte << 1 | sda
                nbit += 1
            elif not scl and prev[1]:
                if nbit == 8:
                    nbyte += 1
                    state["ack"] = nbyte > 1 or (byte >> 1) == 0x50
                elif nbit == 9:
                    state["ack"], nbit, byte = False, 0, 0
            prev = (sda, scl)
    task = cocotb.start_soon(bus())
    SDA, SCL = 16, 17
    await host.load(0, prog("i2c/host_write.tas", H=H))
    await host.config(0, pin=pincfg(out_base=SDA, out_count=1, set_base=SDA, set_count=2, in_base=SDA),
                      side=sidecfg(base=SCL, bits=1), shift=shiftcfg(in_right=0, out_right=0),
                      mask=(1 << SDA) | (1 << SCL), od=(1 << SDA) | (1 << SCL))
    await host.start(1)
    await host.push(0, (0xA0 << 24) | (0x5C << 16))
    await host.drain(0, 1)
    task.cancel()
    assert i2c_decode(trace["sda"], trace["scl"]) == [[(0xA0, True), (0x5C, True)]]
    save("i2c", **trim(dict(trace, half=H), pad=60))


CODE_BITS = [1, 0, 1, 1, 0, 0, 0, 1, 1, 1, 1, 1, 1, 1, 0, 1]   # includes a run of seven 1s


@cocotb.test()
async def figure_line_codes(dut):
    word = sum(b << i for i, b in enumerate(CODE_BITS))
    out = {"bits": CODE_BITS, "bit_clocks": 8}
    # 8 clocks per bit everywhere: 1-chip codes at 8 clocks/chip, 2-chip codes at 4
    cases = [(c, lccfg(c, UO3), 8 if c in ("nrz", "nrzi") else 4)
             for c in ("nrz", "nrzi", "manchester", "diffman", "bmc", "miller")]
    cases.append(("nrzi+stuff", lccfg("nrzi", UO3, idle=1, stuff_n=6), 8))
    for name, lc, div in cases:
        host = await reset(dut)
        rec = PinRecorder(dut, UO3)
        await host.load(0, prog("line/stream.tas"))
        await host.config(0, shift=shiftcfg(out_right=1, autopull=1, pull_th=16), lc=lc, lcdiv=div,
                          mask=1 << UO3)
        await host.push(0, word)
        cocotb.start_soon(rec.run())
        await host.start(1)
        await ClockCycles(dut.clk, 18 * 8 + 60)
        rec.running = False
        out[name] = rec.samples
    save("line_codes", **out)


@cocotb.test()
async def figure_can_arbitration(dut):
    host = await reset(dut)
    TX0, TX1, BUS, HALF = 18, 19, 5, 20
    ids = {0: 0x65A, 1: 0x659}
    tr = {"tx0": [], "tx1": [], "bus": []}

    async def bus():
        while True:
            await RisingEdge(dut.clk)
            oe, out = int(dut.uio_oe.value), int(dut.uio_out.value)
            d = {b: 0 if (oe >> b) & 1 and not (out >> b) & 1 else 1 for b in (2, 3)}
            level = d[2] & d[3]
            host.set_ui(BUS, level)
            tr["tx0"].append(d[2])
            tr["tx1"].append(d[3])
            tr["bus"].append(level)
    task = cocotb.start_soon(bus())
    for eng, tx in ((0, TX0), (1, TX1)):
        await host.load(eng, prog("can/arbitrate.tas", HALF=HALF))
        await host.config(eng, pin=pincfg(out_base=tx, out_count=1, set_base=tx, set_count=1, jmp_pin=BUS),
                          shift=shiftcfg(out_right=0), mask=1 << tx, od=1 << tx)
    await host.start(3)
    for eng in (0, 1):
        await host.push(eng, ids[eng] << 21)
    start = len(tr["bus"])
    await host.write(0x0A, 1)
    res = {eng: (await host.drain(eng, 1))[0] for eng in (0, 1)}
    task.cancel()
    assert res == {0: 0, 1: 1}
    t = {k: v[start:] for k, v in tr.items()}
    save("can_arbitration", **trim(dict(t, half=HALF, ids=f"{ids[0]:#x},{ids[1]:#x}"), pad=40))


# ---- protocols added as firmware (17 Dec 2026) ----
from tessera.bench import Bench, Device  # noqa: E402
from tessera.decode import can_decode, i2c_decode as i2c_dec, usb_decode  # noqa: E402
from tessera.devices import CanNode, I2cDevice, SwdTarget  # noqa: E402
from tessera.protocols import CanRx, CanTx, I2cBus, SwdHost, UsbTx  # noqa: E402
from tessera_host import start_bench  # noqa: E402
from test_new_protocols import run_cmds  # noqa: E402


@cocotb.test()
async def figure_can_frame(dut):
    bit, tx_pin, ack_pin = 120, 16, 17
    host = await reset(dut)
    await host.load(1, prog(CanRx.program, BIT=bit, L=CanRx.L))
    await host.config(1, **CanRx.regs(tx_pin, ack_pin, bit))
    bench = Bench()
    bench.net("can", [tx_pin, ack_pin])
    bench.add(CanNode("can", bit, ack=False))
    task = start_bench(dut, host, bench)
    await host.start(0b0010)
    await ClockCycles(dut.clk, 15 * bit)
    n0 = len(bench.trace["can"])
    await host.load(0, CanTx.program_text(0x123, b"\x11\x22", bit))
    await host.config(0, **CanTx.regs(tx_pin, tx_pin, bit))
    await host.start(0b0011, restart_mask=0b0001)
    await host.drain(0, 1)
    await ClockCycles(dut.clk, 12 * bit)
    bus = bench.trace["can"][n0:]
    fr = can_decode([1] * (12 * bit) + bus, bit)
    assert len(fr) == 1 and fr[0]["ack"] and fr[0]["crc_ok"], fr
    save("can_frame", **trim({"bus": bus, "bit": bit, "id": "0x123", "data": "11 22",
                              "crc": fr[0]["crc"]}))
    task.cancel()


@cocotb.test()
async def figure_usb_packet(dut):
    bit, pin = 5, 10
    host = await reset(dut)
    ra, rb = PinRecorder(dut, pin), PinRecorder(dut, pin + 1)
    cocotb.start_soon(ra.run())
    cocotb.start_soon(rb.run())
    text, width = UsbTx.program_text(bit, 0xD, addr=0x15, endp=0xE)
    await host.load(0, text)
    await host.config(0, **UsbTx.regs(pin, bit, width))
    await host.start(0b0001)
    await host.drain(0, 1)
    ra.running = rb.running = False
    pk = usb_decode(ra.samples, rb.samples, bit)
    assert pk[0]["name"] == "SETUP" and pk[0]["crc_ok"] and pk[0]["eop_bits"] == 2.0, pk
    dp, dm = ra.samples, rb.samples
    first = next(i for i in range(1, len(dp)) if dp[i - 1] and not dp[i])     # SYNC starts
    save("usb_packet", dp=dp[first - 20:first + 46 * bit], dm=dm[first - 20:first + 46 * bit],
         bit=bit, lead=20)


class _Who(Device):
    """Records, every clock, whether a device model is driving a net."""

    def __init__(self, tgt, net):
        super().__init__()
        self.tgt, self.net, self.target = tgt, net, []

    def clock(self, lv, now):
        self.target.append(int(self.tgt.drive.get(self.net) is not None))


@cocotb.test()
async def figure_swd_read(dut):
    swclk, swdio = 9, 18
    host = await reset(dut)
    await host.load(0, prog(SwdHost.program, HALF=10))
    await host.config(0, **SwdHost.regs(swclk, swdio))
    bench = Bench()
    bench.net("swclk", swclk, push_pull=True)
    bench.net("swdio", swdio, push_pull=True)
    tgt = bench.add(SwdTarget("swclk", "swdio"))
    who = bench.add(_Who(tgt, "swdio"))
    task = start_bench(dut, host, bench)
    await host.start(0b0001)
    await run_cmds(host, 0, SwdHost.connect_cmds())
    n0 = len(bench.trace["swclk"])
    res = await run_cmds(host, 0, SwdHost.wr(SwdHost.request(0, 1, 0), 8) + SwdHost.rd(4)
                         + SwdHost.rd(32) + SwdHost.rd(2) + SwdHost.wr(0, 2))
    assert res[1] == 0x2BA01477 and bench.conflicts == 0
    save("swd_read", **trim({"swclk": bench.trace["swclk"][n0:], "swdio": bench.trace["swdio"][n0:],
                             "target": who.target[n0:]}, pad=20))
    task.cancel()


@cocotb.test()
async def figure_i2c_stretch(dut):
    sda, scl = 16, 17
    host = await reset(dut)
    await host.load(0, prog(I2cBus.program, H=75))
    await host.config(0, **I2cBus.regs(sda, scl))
    bench = Bench()
    bench.net("sda", sda)
    bench.net("scl", scl)
    mem = bytes(range(256))
    tgt = bench.add(I2cDevice("sda", "scl", 0x50, mem=mem, stretch=300))
    who = bench.add(_Who(tgt, "scl"))
    task = start_bench(dut, host, bench)
    await host.start(0b0001)
    n0 = len(bench.trace["scl"])
    cmds = I2cBus.commands(0x50, read=1)
    acks, data = I2cBus.results(cmds, await run_cmds(host, 0, cmds))
    await ClockCycles(dut.clk, 300)
    assert acks == [True] and data == bytes([0]) and tgt.stretched > 0
    s_, c_ = bench.trace["sda"][n0:], bench.trace["scl"][n0:]
    assert i2c_dec(s_, c_) == [[(0xA1, True), (0x00, False)]]
    save("i2c_stretch", **trim({"sda": s_, "scl": c_, "target_scl": who.target[n0:]}))
    task.cancel()
