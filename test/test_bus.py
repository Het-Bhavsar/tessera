# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
#
# Receive path, I2C and CAN arbitration. The testbench models the outside world:
# a transmitter with a deliberately wrong clock rate (to exercise clock recovery),
# an I2C target on an open-drain bus, and a wired-AND CAN bus between two engines.

import os

import cocotb
from cocotb.triggers import ClockCycles, RisingEdge

from tessera_host import (contains, i2c_decode, lccfg, line_table, pincfg, prog, ref_line, reset, rxcfg, shiftcfg, sidecfg,
                          stuff, to_bits, to_words)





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




RX_CASES = [
    # name, coding, chip clocks, stuffing (n, mode), idle, align, eof_n, data
    ("USB-style NRZI + stuffing", "nrzi", 5, (6, 0), 1, 0, 7,
     [0x80, 0xC3, 0xFF, 0xFF, 0x00, 0x7E, 0xFF, 0x01]),
    ("10BASE-T-style Manchester", "manchester", 3, (0, 0), 0, 1, 3,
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


async def manchester_loopback(dut, late_fall):
    """Engine 0 transmits Manchester through its coder; engine 1 decodes it with the same table.
    late_fall = 1: the wire falls one clock late, as the Vaaman's pads do (21 Dec 2026)."""
    host = await reset(dut)
    UO3, UI4 = 11, 4
    data = [0x55, 0xD5, 0xDE, 0xAD, 0xBE, 0xEF, 0x01, 0x23]

    async def wire():
        prev = 0
        while True:
            await RisingEdge(dut.clk)
            v = (int(dut.uo_out.value) >> 3) & 1
            host.set_ui(UI4, v | (prev & late_fall))
            prev = v
    cocotb.start_soon(wire())

    await host.load(1, prog("rx/frame_rx.tas"))
    await host.config(1, shift=shiftcfg(in_right=1), lc=lccfg("manchester", 31),
                      lcdiv=3 | rxcfg(UI4, align=1, eof_n=3))
    await host.load(0, prog("line/stream.tas"))
    await host.config(0, shift=shiftcfg(out_right=1, autopull=1, pull_th=32),
                      lc=lccfg("manchester", UO3), lcdiv=3, mask=1 << UO3)
    await host.start(0b0010)
    for w in to_words(data):
        await host.push(0, w)
    await host.start(0b0011, restart_mask=0b0001)
    got = await host.drain(1, 2)
    assert got == to_words(data), f"got {[hex(w) for w in got]}"


@cocotb.test()
async def test_tx_to_rx_same_table(dut):
    await manchester_loopback(dut, late_fall=0)


@cocotb.test()
async def test_tx_to_rx_late_falling_edges(dut):
    await manchester_loopback(dut, late_fall=1)


@cocotb.test()
async def test_new_line_code_from_a_table(dut):
    """Reprogrammability: a line coding the chip was not built for (inverted Manchester, the
    G. E. Thomas convention: 1 = high-to-low, 0 = low-to-high), defined here as a 16-bit table.
    Engine 0 transmits through it, engine 1 receives with the same table: no RTL change.
    The TX pin is checked against a reference encoder written from the definition."""
    host = await reset(dut)
    UO3, UI4 = 11, 4
    thomas = (line_table({(p, b): ([1, 0] if b else [0, 1]) for p in (0, 1) for b in (0, 1)}), 2, 0)
    data = list(b"\x55\x55\xd5\x12" + b"new!")      # preamble, start delimiter, payload
    pin = []

    async def wire():
        while True:
            await RisingEdge(dut.clk)
            v = (int(dut.uo_out.value) >> 3) & 1
            pin.append(v)
            host.set_ui(UI4, v)
    cocotb.start_soon(wire())

    await host.load(1, prog("rx/frame_rx.tas"))
    await host.config(1, shift=shiftcfg(in_right=1), lc=lccfg(thomas, 31),
                      lcdiv=3 | rxcfg(UI4, align=0, eof_n=3))
    await host.load(0, prog("line/stream.tas"))
    await host.config(0, shift=shiftcfg(out_right=1, autopull=1, pull_th=32),
                      lc=lccfg(thomas, UO3), lcdiv=3, mask=1 << UO3)
    await host.start(0b0010)
    for w in to_words(data):
        await host.push(0, w)
    await host.start(0b0011, restart_mask=0b0001)
    got = await host.drain(1, 2)
    assert got == to_words(data), f"got {[hex(w) for w in got]}"
    ref = [c for b in to_bits(data) for c in ([1, 0] if b else [0, 1])]   # independent encoder
    assert contains(pin, [c for c in ref for _ in range(3)]), "TX waveform differs from the definition"


@cocotb.test(skip=os.environ.get("FLOP") == "yes")   # program > 16 words: needs the SRAM build
async def test_i2c_write_with_target(dut):
    """I2C host write at 400 kHz and 100 kHz on open-drain SDA/SCL, checked by a modelled
    I2C target that ACKs and by an independent decoder; SCL period exact on the clock grid."""
    for hz in (400_000, 100_000):
        await i2c_write_case(dut, hz)


async def i2c_write_case(dut, hz):
    host = await reset(dut)
    SDA, SCL = 16, 17                                  # uio[0], uio[1]
    H = round(60_000_000 / (2 * hz))
    target = {"bits": [], "bytes": [], "start": 0, "stop": 0, "ack": False, "addr": 0x50}
    trace = {"sda": [], "scl": []}

    async def bus():
        prev_sda = prev_scl = 1
        count = 0
        while True:
            await RisingEdge(dut.clk)
            oe, out = int(dut.uio_oe.value), int(dut.uio_out.value)
            sda = 0 if ((oe & 1) and not (out & 1)) or target["ack"] else 1
            scl = 0 if ((oe & 2) and not (out & 2)) else 1
            dut.uio_in.value = sda | scl << 1
            trace["sda"].append(sda)
            trace["scl"].append(scl)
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
    bus_task = cocotb.start_soon(bus())

    await host.load(0, prog("i2c/host_write.tas", H=H))
    await host.config(0, pin=pincfg(out_base=SDA, out_count=1, set_base=SDA, set_count=2, in_base=SDA),
                      side=sidecfg(base=SCL, bits=1), shift=shiftcfg(in_right=0, out_right=0),
                      mask=(1 << SDA) | (1 << SCL), od=(1 << SDA) | (1 << SCL))
    await host.start(0b0001)
    await host.push(0, (0xA0 << 24) | (0x5C << 16))   # address 0x50, write; data 0x5C
    acks = (await host.drain(0, 1))[0]
    bus_task.cancel()
    assert target["bytes"] == [0xA0, 0x5C], f"target saw {[hex(b) for b in target['bytes']]}"
    assert target["start"] == 1 and target["stop"] == 1, f"start/stop {target['start']}/{target['stop']}"
    assert acks & 3 == 0, f"ACK bits {acks & 3:02b} (expected both acknowledged)"
    assert i2c_decode(trace["sda"], trace["scl"]) == [[(0xA0, True), (0x5C, True)]]
    scl = trace["scl"]
    rises = [i for i in range(1, len(scl)) if scl[i] and not scl[i - 1]]
    periods = {b - a for a, b in zip(rises[1:], rises[2:9])}
    assert periods == {2 * H}, f"{hz} Hz: SCL periods {periods}, expected {2 * H}"
    dut._log.info(f"I2C {hz // 1000} kHz: address and data ACKed, SCL period {2 * H} clocks")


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
