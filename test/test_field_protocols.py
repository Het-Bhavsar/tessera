# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
#
# Protocols added on 21 Dec 2026 as firmware only: MIDI, LIN, Modbus RTU, SMBus with packet
# error checking, I2S, MDIO, Wiegand and DHT22. The Verilog is unchanged. The far end of every
# wire is a device model from sdk/tessera/devices.py, written from the protocol's description
# with its own parity, checksum and CRC code; the same models run beside the Python chip model
# in sdk/tests/test_field_protocols.py. Everything here runs at the protocol's real timing.

import os

import cocotb
from cocotb.triggers import ClockCycles

from tessera_host import pincfg, prog, reset, shiftcfg, start_bench

from tessera.bench import Bench
from tessera.devices import (Dht22Sensor, I2sReceiver, LinSlave, MdioPhy, ModbusSlave,
                             SerialDevice, SmbusDevice, WiegandController, crc8_smbus_ref)
from tessera.protocols import (Dht22, I2cBus, I2sTx, LinMaster, Mdio, Modbus, WiegandTx,
                               midi_messages, wiegand26)
from tessera.regs import crc_regs

SRAM_ONLY = os.environ.get("FLOP") == "yes"          # programs of more than 16 words
# The Wiegand code takes 1.6 million clocks at real timing; at gate level its times are
# divided by 10 (same program) to keep that run short.
WIEGAND_SCALE = 10 if os.environ.get("GATES") == "yes" else 1
CLK = 60_000_000
UI3, UO1, UO2, UO3, UIO0, UIO1 = 3, 9, 10, 11, 16, 17


async def exchange(host, tx_eng, words, rx_eng, done, limit=20000):
    """Push words to one engine while collecting from another, as tessera.protocols.exchange."""
    words, got = list(words), []
    for _ in range(limit):
        if not words and done(got):
            return got
        if await host.rx_count(rx_eng):
            got.append(await host.pop(rx_eng))
        elif words and (await host.status(tx_eng) >> 12) & 7 < 2:
            await host.push(tx_eng, words.pop(0))
    raise AssertionError("no answer on the wire")


async def run_cmds(host, eng, cmds):
    out, pending = [], 0
    for word, res in cmds:
        while (await host.status(eng) >> 12) & 7 >= 2:
            if pending and await host.rx_count(eng):
                out.append(await host.pop(eng))
                pending -= 1
        await host.push(eng, word)
        pending += res
    while pending:
        if await host.rx_count(eng):
            out.append(await host.pop(eng))
            pending -= 1
    return out


@cocotb.test()
async def test_midi_out_and_in(dut):
    """MIDI is a UART at 31,250 baud: 1,920 clocks per bit at 60 MHz, exactly. Engine 0 sends
    three messages to a model of a synth; a model of a keyboard plays into engine 1 with
    running status and a clock byte in the middle of a message."""
    host = await reset(dut)
    bench = Bench()
    bench.net("out", UO1, push_pull=True)
    bench.net("in", UI3)
    synth = bench.add(SerialDevice(rx="out", bit=1920))
    keys = bench.add(SerialDevice(tx="in", bit=1920))
    await host.load(0, prog("uart/tx.tas", BIT=1920))
    await host.config(0, pin=pincfg(out_base=UO1, out_count=1, set_base=UO1, set_count=1),
                      shift=shiftcfg(out_right=1), mask=1 << UO1)
    await host.load(1, prog("uart/rx.tas", BIT=1920))
    await host.config(1, pin=pincfg(in_base=UI3), shift=shiftcfg(in_right=1))
    task = start_bench(dut, host, bench)
    await host.start(0b0011)
    keys.send(bytes([0x92, 64, 90, 0xF8, 67, 80]), at=bench.now + 500)
    sent = [0x90, 60, 100, 0xB1, 7, 127, 0x80, 60, 0]
    got = await exchange(host, 0, sent, 1, lambda g: len(g) >= 6)
    assert midi_messages(bytes(w & 0xFF for w in got)) == [(0x92, 64, 90), (0xF8,), (0x92, 67, 80)]
    while len(synth.received) < len(sent):
        await ClockCycles(dut.clk, 2000)
    task.kill()
    assert midi_messages(synth.data()) == [(0x90, 60, 100), (0xB1, 7, 127), (0x80, 60, 0)]
    assert synth.errors == []


@cocotb.test(skip=SRAM_ONLY)
async def test_lin_publish_and_subscribe(dut):
    """LIN at 19,200 baud: a 13-bit break, sync 0x55, the protected ID, data and the enhanced
    checksum. A slave model checks break length, sync, ID parity and checksum, takes the frame
    the master publishes, and answers the header of the frame it publishes itself. Engine 1
    hears the bus, so the master reads the slave's answer."""
    host = await reset(dut)
    bit = round(CLK / 19200)
    bench = Bench()
    bench.net("lin", [UO1, UI3])
    node = bench.add(LinSlave("lin", bit, publish={0x11: b"\x12\x34\x56"}, subscribe={0x22: 2}))
    await host.load(0, prog(LinMaster.program, **LinMaster.defines(bit)))
    await host.config(0, **LinMaster.regs(UO1))
    await host.load(1, prog(LinMaster.rx_program, BIT=bit))
    await host.config(1, **LinMaster.rx_regs(UI3))
    task = start_bench(dut, host, bench)
    await host.start(0b0011)
    await ClockCycles(dut.clk, 200)
    got = await exchange(host, 0, LinMaster.words(0x22, b"\xa5\x5a"), 1, lambda g: len(g) >= 6)
    assert LinMaster.parse(got) == (0x22, b"\xa5\x5a", True)
    got = await exchange(host, 0, LinMaster.words(0x11), 1, lambda g: len(g) >= 7)
    assert LinMaster.parse(got) == (0x11, b"\x12\x34\x56", True)
    task.kill()
    assert node.frames == [(0x22, b"\xa5\x5a", True)]
    assert node.headers == [0x22, 0x11] and node.errors == []
    assert [n for _, n in node.breaks] == [13 * bit, 13 * bit]


@cocotb.test(skip=SRAM_ONLY)
async def test_modbus_rtu_read_and_write(dut):
    """Modbus RTU at 115,200 baud, 8N2. Engine 0 sends the request and appends the CRC-16 from
    its CRC unit; a server model checks the CRC with its own code and answers. Engine 1 takes
    the answer byte by byte, checks its CRC and reports the end of the frame."""
    host = await reset(dut)
    bit = round(CLK / 115200)
    bench = Bench()
    bench.net("tx", UO1, push_pull=True)
    bench.net("rx", UI3)
    unit = bench.add(ModbusSlave("tx", "rx", bit, addr=0x11,
                                 registers={0x6B: 0xAE41, 0x6C: 0x5652, 0x6D: 0x4340}))
    d = Modbus.defines(bit)
    await host.load(0, prog(Modbus.program, **d))
    await host.config(0, **Modbus.regs(UO1))
    await host.load(1, prog(Modbus.rx_program, **d))
    await host.config(1, **Modbus.rx_regs(UI3))
    task = start_bench(dut, host, bench)
    await host.start(0b0011)
    done = lambda g: bool(g) and g[-1] >= 0x100

    req = bytes([0x11, 3, 0, 0x6B, 0, 3])
    ans, ok = Modbus.parse(await exchange(host, 0, Modbus.words(req), 1, done))
    assert ok and ans == bytes([0x11, 3, 6, 0xAE, 0x41, 0x56, 0x52, 0x43, 0x40])
    req = bytes([0x11, 6, 0, 1, 0, 3])
    ans, ok = Modbus.parse(await exchange(host, 0, Modbus.words(req), 1, done))
    assert ok and ans == req and unit.reg[1] == 3
    ans, ok = Modbus.parse(await exchange(host, 0, Modbus.words(bytes([0x11, 0x2B])), 1, done))
    assert ok and ans == bytes([0x11, 0xAB, 1])
    task.kill()
    assert unit.bad_crc == 0 and unit.errors == [] and len(unit.requests) == 3
    # the three requests were at least 3.5 characters apart on the wire
    starts = [t for _, t in unit.received]
    gaps = [b - a for a, b in zip(starts, starts[1:]) if b - a > 20 * bit]
    assert len(gaps) == 2 and min(gaps) >= round((11 + 38.5) * bit) - 2


@cocotb.test(skip=SRAM_ONLY)
async def test_smbus_with_pec(dut):
    """SMBus Read Word and Write Byte with packet error checking, at 400 kHz. The PEC (CRC-8
    over every byte of the message) is computed and checked by engine 1's CRC unit; the device
    model checks and makes its PEC with its own code."""
    host = await reset(dut)
    bench = Bench()
    bench.net("sda", UIO0)
    bench.net("scl", UIO1)
    mem = bytearray(256)
    mem[0x10:0x12] = b"\x7b\x2a"
    dev = bench.add(SmbusDevice("sda", "scl", 0x2C, mem=mem, read_len=2))
    await host.load(0, prog(I2cBus.program, H=round(CLK / 800_000)))
    await host.config(0, **I2cBus.regs(UIO0, UIO1))
    task = start_bench(dut, host, bench)
    await host.start(0b0001)

    async def crc8(data):                               # on engine 1, while engine 0 stays up
        await host.start(0b0001, restart_mask=0)
        await host.load(1, prog("crc/crc_bytes.tas", COUNT=len(data) - 1))
        await host.config(1, **crc_regs("CRC-8/SMBUS"))
        await host.start(0b0011, restart_mask=0b0010)
        for b in data:
            await host.push(1, b << 24)
        return (await host.drain(1, 1))[0]

    cmds = I2cBus.commands(0x2C, write=bytes([0x10]), read=3)        # Read Word + PEC
    acks, data = I2cBus.results(cmds, await run_cmds(host, 0, cmds))
    assert all(acks) and data[:2] == b"\x7b\x2a"
    assert await crc8([0x58, 0x10, 0x59] + list(data)) == 0, "PEC of the answer is wrong"

    pec = await crc8([0x58, 0x20, 0x99])                             # Write Byte + PEC
    cmds = I2cBus.commands(0x2C, write=bytes([0x20, 0x99, pec]))
    acks, _ = I2cBus.results(cmds, await run_cmds(host, 0, cmds))
    await ClockCycles(dut.clk, 400)
    task.kill()
    assert all(acks) and dev.pec_ok == [True] and dev.mem[0x20] == 0x99
    assert pec == crc8_smbus_ref([0x58, 0x20, 0x99])


@cocotb.test(skip=SRAM_ONLY)
async def test_i2s_stereo_frames(dut):
    """I2S, 32 bits per channel: every BCLK half period is exactly 10 clocks (46,875 Hz
    sample rate), WS changes one BCLK before each word, and a DAC model gets every word."""
    host = await reset(dut)
    bench = Bench()
    bench.net("sd", UO1, push_pull=True)
    bench.net("bclk", UO2, push_pull=True)
    bench.net("ws", UO3, push_pull=True)
    dac = bench.add(I2sReceiver("bclk", "ws", "sd"))
    await host.load(0, prog(I2sTx.program, HALF=10))
    await host.config(0, **I2sTx.regs(UO1, UO2))
    task = start_bench(dut, host, bench)
    frames = [(0x80000001, 0x7FFFFFFE), (0x12345678, 0x9ABCDEF0), (0xFFFFFF00, 0x000000FF),
              (0xDEADBEEF, 0x00C0FFEE)]
    words = [w for f in [(0, 0)] + frames + [(0, 0)] for w in f]      # one frame of silence first
    for w in words[:2]:
        await host.push(0, w)
    await host.start(0b0001)
    for w in words[2:]:
        await host.push(0, w)
    await ClockCycles(dut.clk, 64 * 20 * 3)
    task.kill()
    n = len(frames)
    assert dac.left[:n] == [f[0] for f in frames]
    assert dac.right[:n + 1] == [0] + [f[1] for f in frames]
    assert dac.errors == [] and set(dac.halves[4:4 + 64 * 2 * (n + 1)]) == {10}


@cocotb.test()
async def test_mdio_read_and_write(dut):
    """MDIO clause 22 at 1.875 MHz on one open-drain pin: read two ID registers of a PHY model,
    write its control register, read it back, and get no answer from an empty address."""
    host = await reset(dut)
    bench = Bench()
    bench.net("mdc", UO1, push_pull=True)
    bench.net("mdio", UIO0)
    phy = bench.add(MdioPhy("mdc", "mdio", addr=5, regs={2: 0x0022, 3: 0x1622}))
    await host.load(0, prog(Mdio.program, HALF=16))
    await host.config(0, **Mdio.regs(UO1, UIO0))
    task = start_bench(dut, host, bench)
    await host.start(0b0001)

    async def frame(phy_addr, reg, value=None):
        got = []
        for b in Mdio.frame(phy_addr, reg, value):
            await host.push(0, b << 24)
            got.append((await host.drain(0, 1))[0] & 0xFF)
        return None if got[5] & 1 else got[6] << 8 | got[7]

    assert await frame(5, 2) == 0x0022 and await frame(5, 3) == 0x1622
    await frame(5, 0, 0x1200)
    assert phy.regs[0] == 0x1200 and await frame(5, 0) == 0x1200
    assert await frame(7, 2) is None
    task.kill()
    assert phy.log == [("r", 2, 0x0022), ("r", 3, 0x1622), ("w", 0, 0x1200), ("r", 0, 0x1200)]


@cocotb.test()
async def test_wiegand_26_bits(dut):
    """A 26-bit Wiegand code at real timing (divided by 10 at gate level): 50 us pulses, one
    bit per millisecond. The controller model checks every pulse width and gap and both
    parity bits."""
    host = await reset(dut)
    bench = Bench()
    bench.net("d0", UO1, push_pull=True)
    bench.net("d1", UO2, push_pull=True)
    ctl = bench.add(WiegandController("d0", "d1", scale=WIEGAND_SCALE))
    await host.load(0, prog(WiegandTx.program, **WiegandTx.defines(CLK, scale=WIEGAND_SCALE)))
    await host.config(0, **WiegandTx.regs(UO1))
    task = start_bench(dut, host, bench)
    await host.start(0b0001)
    await host.push(0, wiegand26(0x5A, 0xC33C) << 6)
    while len(ctl.bits) < 26:
        await ClockCycles(dut.clk, 20000)
    task.kill()
    assert ctl.code26() == (0x5A, 0xC33C, True) and ctl.errors == []


@cocotb.test(skip=SRAM_ONLY)
async def test_dht22_reading(dut):
    """DHT22 at real timing: a 2 ms start pulse, then the sensor model's 40 bits, told apart by
    how long the line stays high (26 us or 70 us). 65.2 % and -10.1 degrees, checksum right."""
    host = await reset(dut)
    bench = Bench()
    bench.net("dq", UIO0)
    sensor = bench.add(Dht22Sensor("dq", humidity=65.2, temp_c=-10.1))
    await host.load(0, prog(Dht22.program, **Dht22.defines(CLK)))
    await host.config(0, **Dht22.regs(UIO0))
    task = start_bench(dut, host, bench)
    await host.start(0b0001)
    await host.push(0, 0)
    while await host.rx_count(0) < 2:                   # a reading takes about 6 ms
        await ClockCycles(dut.clk, 10000)
    assert Dht22.parse(await host.drain(0, 2)) == (65.2, -10.1, True)
    task.kill()
    assert sensor.starts == [120000]
