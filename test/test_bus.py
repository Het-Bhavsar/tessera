# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
#
# Receive path, I2C and CAN arbitration. The testbench models the outside world:
# a transmitter with a deliberately wrong clock rate (to exercise clock recovery),
# an I2C target on an open-drain bus, and a wired-AND CAN bus between two engines.

import os

import cocotb
from cocotb.triggers import ClockCycles, RisingEdge

from tessera_host import lccfg, pincfg, ref_line, reset, shiftcfg, sidecfg, stuff

PROG_DIR = os.path.join(os.path.dirname(__file__), "..", "programs")


def prog(name, **defines):
    text = open(os.path.join(PROG_DIR, name)).read()
    return "".join(f".define {k} {v}\n" for k, v in defines.items()) + text


def rxcfg(pin, align=0, eof_n=0, crc=0, inv=0):
    return (pin | align << 5 | eof_n << 6 | crc << 10 | inv << 11) << 16


async def drive_chips(dut, host, pin, chips, period, idle):
    """Drive a chip sequence on a ui pin with a (possibly wrong) chip period in clocks."""
    host.set_ui(pin, idle)
    await ClockCycles(dut.clk, 20)
    k = 0
    while True:
        idx = int(k / period)
        if idx >= len(chips):
            break
        host.set_ui(pin, chips[idx])
        await RisingEdge(dut.clk)
        k += 1
    host.set_ui(pin, chips[-1])                        # hold the last level


def to_bits(data):
    return [(b >> k) & 1 for b in data for k in range(8)]


def to_words(data):
    return [int.from_bytes(bytes(data[i:i + 4]), "little") for i in range(0, len(data), 4)]


RX_CASES = [
    # name, coding, chip clocks, stuffing (n, mode), idle, align, eof_n, data
    ("USB-style NRZI + stuffing", "nrzi", 5, (6, 0), 1, 0, 7,
     [0x80, 0xC3, 0xFF, 0xFF, 0x00, 0x7E, 0xFF, 0x01]),
    ("10BASE-T-style Manchester", "manchester", 3, (0, 0), 0, 1, 2,
     [0x55, 0x55, 0xD5, 0x12, 0x34, 0x56, 0x78, 0x9A]),
    ("CAN-style NRZ + stuffing", "nrz", 6, (5, 1), 1, 0, 8,
     [0xF0, 0x0F, 0x00, 0xFF, 0x3C, 0xA5, 0x81, 0x7E]),
]


@cocotb.test()
async def test_rx_clock_recovery(dut):
    """Decode three codings with the transmitter's clock 0.5% fast and 0.5% slow."""
    for name, code, div, (sn, sm), idle, align, eof_n, data in RX_CASES:
        for drift in (+0.005, -0.005):
            host = await reset(dut)
            UI4 = 4
            host.set_ui(UI4, idle)
            await host.load(1, prog("rx/frame_rx.tas"))
            await host.config(1, shift=shiftcfg(in_right=1),
                              lc=lccfg(code, 31, idle=idle, stuff_n=sn, stuff_mode=sm),
                              lcdiv=div | rxcfg(UI4, align=align, eof_n=eof_n))
            await host.start(0b0010)
            wire = stuff(to_bits(data), sn, sm) if sn else to_bits(data)
            chips = ref_line(wire, code, start_level=idle)
            await drive_chips(dut, host, UI4, chips, div * (1 + drift), idle)
            await ClockCycles(dut.clk, 40 * div)
            got = await host.drain(1, 2)
            want = to_words(data)
            assert got == want, (f"{name}, drift {drift:+.1%}: got {[hex(w) for w in got]}, "
                                 f"want {[hex(w) for w in want]}")
            dut._log.info(f"{name}: {len(data)} bytes decoded with {drift:+.1%} clock error")


@cocotb.test()
async def test_tx_to_rx_same_table(dut):
    """Engine 0 transmits Manchester through its coder; engine 1 decodes it with the same table."""
    host = await reset(dut)
    UO3, UI4 = 11, 4
    data = [0x55, 0xD5, 0xDE, 0xAD, 0xBE, 0xEF, 0x01, 0x23]

    async def wire():
        while True:
            await RisingEdge(dut.clk)
            host.set_ui(UI4, (int(dut.uo_out.value) >> 3) & 1)
    cocotb.start_soon(wire())

    await host.load(1, prog("rx/frame_rx.tas"))
    await host.config(1, shift=shiftcfg(in_right=1), lc=lccfg("manchester", 31),
                      lcdiv=3 | rxcfg(UI4, align=1, eof_n=2))
    await host.load(0, prog("line/stream.tas"))
    await host.config(0, shift=shiftcfg(out_right=1, autopull=1, pull_th=32),
                      lc=lccfg("manchester", UO3), lcdiv=3, mask=1 << UO3)
    await host.start(0b0010)
    for w in to_words(data):
        await host.push(0, w)
    await host.start(0b0011, restart_mask=0b0001)
    got = await host.drain(1, 2)
    assert got == to_words(data), f"got {[hex(w) for w in got]}"


@cocotb.test(skip=os.environ.get("FLOP") == "yes")   # program > 16 words: needs the SRAM build
async def test_i2c_write_with_target(dut):
    """I2C host write on open-drain SDA/SCL, checked by a modelled I2C target that ACKs."""
    host = await reset(dut)
    SDA, SCL = 16, 17                                  # uio[0], uio[1]
    target = {"bits": [], "bytes": [], "start": 0, "stop": 0, "ack": False, "addr": 0x50}

    async def bus():
        prev_sda = prev_scl = 1
        count = 0
        while True:
            await RisingEdge(dut.clk)
            oe, out = int(dut.uio_oe.value), int(dut.uio_out.value)
            sda = 0 if ((oe & 1) and not (out & 1)) or target["ack"] else 1
            scl = 0 if ((oe & 2) and not (out & 2)) else 1
            dut.uio_in.value = sda | scl << 1
            if scl and prev_scl and prev_sda and not sda:
                target["start"] += 1
                count = 0
                target["bits"] = []
            if scl and prev_scl and not prev_sda and sda:
                target["stop"] += 1
            if scl and not prev_scl:                   # rising SCL: sample
                if count < 8:
                    target["bits"].append(sda)
                count += 1
            if not scl and prev_scl:                   # falling SCL: drive or release ACK
                if count == 8:
                    target["bytes"].append(int("".join(map(str, target["bits"])), 2))
                    target["bits"] = []
                    target["ack"] = target["bytes"][0] >> 1 == target["addr"]
                elif count == 9:
                    target["ack"] = False
                    count = 0
            prev_sda, prev_scl = sda, scl
    cocotb.start_soon(bus())

    await host.load(0, prog("i2c/host_write.tas", Q=7))
    await host.config(0, pin=pincfg(out_base=SDA, out_count=1, set_base=SDA, set_count=2, in_base=SDA),
                      side=sidecfg(base=SCL, bits=1), shift=shiftcfg(in_right=0, out_right=0),
                      mask=(1 << SDA) | (1 << SCL), od=(1 << SDA) | (1 << SCL))
    await host.start(0b0001)
    await host.push(0, (0xA0 << 24) | (0x5C << 16))   # address 0x50, write; data 0x5C
    acks = (await host.drain(0, 1))[0]
    assert target["bytes"] == [0xA0, 0x5C], f"target saw {[hex(b) for b in target['bytes']]}"
    assert target["start"] == 1 and target["stop"] == 1, f"start/stop {target['start']}/{target['stop']}"
    assert acks & 3 == 0, f"ACK bits {acks & 3:02b} (expected both acknowledged)"


@cocotb.test(skip=os.environ.get("FLOP") == "yes")   # program > 16 words: needs the SRAM build
async def test_can_arbitration(dut):
    """Two engines arbitrate on a wired-AND bus; the lower identifier wins, bit-exact."""
    host = await reset(dut)
    TX0, TX1, BUS = 18, 19, 5                          # uio[2], uio[3], ui[5]
    HALF = 20
    ids = {0: 0x65A, 1: 0x659}                         # 0x659 < 0x65A: engine 1 must win
    bus_trace = []

    async def bus():
        while True:
            await RisingEdge(dut.clk)
            oe, out = int(dut.uio_oe.value), int(dut.uio_out.value)
            level = 0 if any((oe >> b) & 1 and not (out >> b) & 1 for b in (2, 3)) else 1
            host.set_ui(BUS, level)
            bus_trace.append(level)
    cocotb.start_soon(bus())

    for eng, tx in ((0, TX0), (1, TX1)):
        await host.load(eng, prog("can/arbitrate.tas", HALF=HALF))
        await host.config(eng, pin=pincfg(out_base=tx, out_count=1, set_base=tx, set_count=1,
                                          jmp_pin=BUS),
                          shift=shiftcfg(out_right=0), mask=1 << tx, od=1 << tx)
    await host.start(0b0011)
    for eng in (0, 1):
        await host.push(eng, ids[eng] << 21)
    start = len(bus_trace)
    await host.write(0x0A, 1)                          # event 0: both start on the same clock
    results = {eng: (await host.drain(eng, 1))[0] for eng in (0, 1)}
    assert results == {0: 0, 1: 1}, f"won/lost: {results}"
    trace = bus_trace[start:]
    first = trace.index(0)                             # first dominant bit on the bus
    lead = f"{ids[1]:011b}".index("0")                 # recessive bits before it
    start_bit = first - lead * 2 * HALF
    sampled = [trace[start_bit + HALF + 2 * HALF * k] for k in range(11)]
    on_bus = int("".join(map(str, sampled)), 2)
    assert on_bus == ids[1], f"bus carried {on_bus:#x}, expected winner {ids[1]:#x}"
