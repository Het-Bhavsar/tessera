# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
#
# Protocols added on 18 Dec 2026, after the RTL was finished, as firmware only: WS2812 LEDs
# (a new line-coder table entry), DMX512 send and receive, 1-Wire with the CRC-8 on chip,
# DALI forward and backward frames (Manchester send and receive with clock recovery), NEC
# infrared send (the engine makes the 38 kHz carrier) and receive. The far end of every wire
# is a device model from sdk/tessera/devices.py, written from the protocol specifications.
# DALI and NEC run at 1/20 of their real durations here (every timing constant divided by
# 20, same programs); the Python chip model runs them at full time scale (sdk/tests).

import os

import cocotb
from cocotb.triggers import ClockCycles

from tessera_host import prog, reset, start_bench

from tessera.bench import Bench
from tessera.devices import (DaliGear, DmxReceiver, IrReceiver, NecRemote, OneWireDevice,
                             Ws2812Chain)
from tessera.protocols import Dali, DmxRx, DmxTx, NecRx, NecTx, OneWire, Ws2812, _nec_timing

SRAM_ONLY = os.environ.get("FLOP") == "yes"          # these programs need more than 16 words
CLK = 60_000_000
UO1, UI3, UIO0 = 9, 3, 16


async def setup(dut, eng, program, regs, **defines):
    host = await reset(dut)
    await host.load(eng, prog(program, **defines))
    await host.config(eng, **regs)
    return host


async def run_cmds(host, eng, cmds):
    """Push command words; collect result words without letting a 2-deep FIFO deadlock."""
    out, pending = [], 0
    for word, res in cmds:
        while (await host.status(eng) >> 12) & 7 >= 2:
            if pending and await host.rx_count(eng):
                out.append(await host.pop(eng))
                pending -= 1
        await host.write(0x10 * (eng + 1), word)
        pending += res
    while pending:
        if await host.rx_count(eng):
            out.append(await host.pop(eng))
            pending -= 1
    return out


@cocotb.test()
async def test_ws2812_led_chain(dut):
    """Four WS2812 LEDs, two frames. The bits come out of the line coder with the `ws2812`
    table entry (3 chips per bit); an LED-chain model checks every high and low time against
    the datasheet windows and latches after 50 us low."""
    chip = 24
    host = await setup(dut, 0, Ws2812.program, Ws2812.regs(UO1, chip))
    bench = Bench()
    bench.net("din", UO1, push_pull=True)
    leds = bench.add(Ws2812Chain("din", 4))
    task = start_bench(dut, host, bench)
    frames = [[(255, 0, 0), (0, 255, 0), (0, 0, 255), (0x12, 0x34, 0x56)],
              [(1, 2, 3), (0x80, 0x40, 0x20), (0, 0, 0), (255, 255, 255)]]
    started = False
    for colors in frames:
        words = [Ws2812.word(c) for c in colors]
        for w in words[:2]:
            await host.push(0, w)
        if not started:
            await host.start(0b0001)
            started = True
        for w in words[2:]:
            await host.push(0, w)
        while True:
            st = await host.status(0)
            if (st >> 12) & 7 == 0 and (st >> 10) & 1 and (st >> 9) & 1:
                break
        await ClockCycles(dut.clk, 60 * 80)          # > 50 us low: the LEDs latch
    task.cancel()
    assert leds.frames == frames, leds.frames
    assert leds.errors == [], leds.errors[:5]


@cocotb.test(skip=SRAM_ONLY)
async def test_dmx512_send_and_receive(dut):
    """DMX512 at 250 kbit/s: engine 0 sends BREAK (176 us), MARK AFTER BREAK (12 us), start code
    and slots; engine 1 receives them from the same wire and reports the BREAK. A DMX receiver
    model checks break, MAB and every 8N2 slot."""
    bit = CLK // 250_000
    host = await setup(dut, 0, DmxTx.program, DmxTx.regs(UO1), BIT=bit, BRK=176 * 60, MAB=12 * 60)
    await host.load(1, prog(DmxRx.program, BIT=bit))
    await host.config(1, **DmxRx.regs(UI3))
    bench = Bench()
    bench.net("dmx", [UO1, UI3], push_pull=True)
    rx_model = bench.add(DmxReceiver("dmx"))
    task = start_bench(dut, host, bench)
    await host.start(0b0011)
    slots = bytes([0, 1, 0x80, 0xFF, 0x55, 0xAA, 17, 200])
    words = DmxTx.words(slots) + DmxTx.words(slots[::-1])
    got = []
    for _ in range(4000):                                # host loop: pop first, then push
        st1 = await host.status(1)
        if (st1 >> 15) & 7:
            got.append(await host.pop(1))
            continue
        if words and (await host.status(0) >> 12) & 7 < 2:
            await host.write(0x10, words.pop(0))
        elif not words and len([p for p in DmxRx.packets(got) if p[0] is not None and
                                len(p[1]) == len(slots)]) == 2:
            break
    task.cancel()
    pk = [p for p in DmxRx.packets(got) if p[0] is not None]   # a power-up low reads as a BREAK too
    assert pk == [(0, slots, 0), (0, slots[::-1], 0)], pk
    assert [(p[0], bytes(p[1])) for p in rx_model.packets if p[0] is not None] == \
        [(0, slots), (0, slots[::-1])], rx_model.packets
    assert rx_model.errors == [], rx_model.errors


@cocotb.test(skip=SRAM_ONLY)
async def test_onewire_read_rom_crc(dut):
    """1-Wire at standard speed on an open-drain uio pin with a pull-up: reset and presence,
    READ ROM (0x33), 8 bytes back; the engine's CRC unit (CRC-8/MAXIM) checks them on chip.
    The device model (DS18B20-like) checks the slot timing it sees."""
    host = await setup(dut, 0, OneWire.program, OneWire.regs(UIO0), US=60)
    bench = Bench()
    bench.net("dq", UIO0)
    dev = bench.add(OneWireDevice("dq"))
    task = start_bench(dut, host, bench)
    await host.start(0b0001)
    res = await run_cmds(host, 0, OneWire.commands(b"\x33", 8, crc=True))
    task.cancel()
    assert res[0] & 1 == 0, "no presence pulse"
    assert bytes(w & 0xFF for w in res[1:9]) == dev.rom, res
    assert res[9] & 0xFF == 0, "CRC-8 residue must be 0"
    assert dev.log == [("rom", 0x33)] and dev.errors == [], (dev.log, dev.errors)


@cocotb.test(skip=SRAM_ONLY)
async def test_dali_forward_and_backward_frames(dut):
    """DALI at 1/20 time scale: forward frames from the line coder (Manchester, idle high);
    a control-gear model checks every edge interval and answers queries with backward frames,
    received through the line decoder with clock recovery (same table)."""
    te = CLK // 2400 // 20
    host = await setup(dut, 0, Dali.program, Dali.regs(UO1, UI3, te), TE=te, TMO=30 * te // 66)
    bench = Bench()
    bench.net("tx", UO1, push_pull=True)
    bench.net("rx", UI3, push_pull=True)
    gear = bench.add(DaliGear("tx", "rx", short=5, te=te))
    task = start_bench(dut, host, bench)
    await host.start(0b0001)

    async def send(a, d, answer):
        res = await run_cmds(host, 0, [(Dali.word(a, d, answer), int(answer))])
        return Dali.answer(res[0]) if answer else None

    first = await send(5 << 1 | 1, 0x91, True)
    tr = bench.trace["tx"]
    edges = [(i, tr[i]) for i in range(1, len(tr)) if tr[i] != tr[i - 1]]
    assert first == 0xFF, (first, gear.frames, gear.errors, edges[:8])   # QUERY CONTROL GEAR PRESENT
    await send(5 << 1, 0x80, False)                          # DAPC 0x80
    assert await send(5 << 1 | 1, 0xA0, True) == 0x80        # QUERY ACTUAL LEVEL
    assert await send(6 << 1 | 1, 0xA0, True) is None        # nobody at address 6
    task.cancel()
    assert gear.frames == [(11, 0x91), (10, 0x80), (11, 0xA0), (13, 0xA0)], gear.frames
    assert gear.errors == [] and gear.level == 0x80, gear.errors


@cocotb.test(skip=SRAM_ONLY)
async def test_nec_infrared_send_and_receive(dut):
    """NEC infrared at 1/20 time scale: engine 0 makes the carrier and the pulse-distance
    frame (an IR receiver model measures every carrier period and decodes it); engine 1 reads a
    remote through a demodulating receiver model: a frame, a repeat code, another frame."""
    sc = 20
    host = await setup(dut, 0, NecTx.program, NecTx.regs(UO1), **_nec_timing(CLK, 38_000, sc))
    await host.load(1, prog(NecRx.program, **NecRx.defines(CLK, sc)))
    await host.config(1, **NecRx.regs(UI3))
    bench = Bench()
    bench.net("led", UO1, push_pull=True)
    bench.net("ir", UI3, push_pull=True)
    ir = bench.add(IrReceiver("led", time_scale=sc))
    remote = bench.add(NecRemote("ir", time_scale=sc))
    task = start_bench(dut, host, bench)
    await host.start(0b0011)
    await host.push(0, NecTx.code(0x04, 0x08))
    remote.send(0x10, 0x5A)
    remote.repeat()
    remote.send(0x22, 0x33)
    words = []
    while len(words) < 3 or not ir.codes:
        await ClockCycles(dut.clk, 5000)
        if await host.rx_count(1):
            words.append(await host.pop(1))
    got = [NecRx.decode(w) for w in words]
    task.cancel()
    assert got == [(0x10, 0x5A, True), ("repeat",), (0x22, 0x33, True)], got
    assert ir.codes == [(0x04, 0x08, True)] and ir.errors == [], (ir.codes, ir.errors)
    hz = ir.carrier_hz()
    assert 36_000 <= min(hz) and max(hz) <= 40_000, (min(hz), max(hz))
