# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
#
# Protocol tests. Every protocol is a program (sdk/tessera/programs/*.tas) plus configuration;
# nothing here is hard-wired in RTL. Outputs are checked with independent
# Python decoders/encoders written from the protocol definitions.

import os
import random

import cocotb
from cocotb.triggers import ClockCycles, RisingEdge

from tessera_host import (E_STATUS, R_CTRL, PinRecorder, ereg, contains, crc_bits, edge_times, lccfg, pincfg, prog, ref_line, spi_decode,
                          reset, shiftcfg, sidecfg, stuff, uart_decode)




# pin numbers in the 24-bit pin vector
UO1, UO2, UO3, UO4, UO5 = 9, 10, 11, 12, 13
UI3, UI4, UI5 = 3, 4, 5


async def setup_uart_tx(host, eng, pin, bit):
    await host.load(eng, prog("uart/tx.tas", BIT=bit))
    await host.config(eng, pin=pincfg(out_base=pin, out_count=1, set_base=pin, set_count=1),
                      shift=shiftcfg(out_right=1), mask=1 << pin)


async def setup_uart_rx(host, eng, pin, bit):
    await host.load(eng, prog("uart/rx.tas", BIT=bit))
    await host.config(eng, pin=pincfg(in_base=pin), shift=shiftcfg(in_right=1))


async def setup_spi(host, eng, mosi, sck, miso, half, mode=0):
    cpol, cpha = mode >> 1, mode & 1
    await host.load(eng, prog("spi/host_cpha1.tas" if cpha else "spi/host.tas", HALF=half, CPOL=cpol))
    await host.config(eng, pin=pincfg(out_base=mosi, out_count=1, in_base=miso),
                      side=sidecfg(base=sck, bits=1),
                      shift=shiftcfg(in_right=0, out_right=0, autopush=1, autopull=1,
                                     push_th=8, pull_th=8),
                      mask=(1 << mosi) | (1 << sck))


async def uart_drive(dut, host, pin, data, bit):
    """Testbench UART transmitter (8N1, LSB first) on a ui pin."""
    for byte in data:
        frame = [0] + [(byte >> k) & 1 for k in range(8)] + [1, 1]
        for b in frame:
            host.set_ui(pin, b)
            await ClockCycles(dut.clk, bit)



@cocotb.test()
async def test_uart_tx_exact_timing(dut):
    """UART TX from absolute-time I/O: every edge lands on an exact multiple of BIT clocks."""
    host = await reset(dut)
    BIT = 20
    data = [0x55, 0xA3, 0x00, 0xFF, 0x3C]
    rec = PinRecorder(dut, UO1)
    cocotb.start_soon(rec.run())
    await setup_uart_tx(host, 0, UO1, BIT)
    await host.start(0b0001)
    for d in data:
        await host.push(0, d)
    await ClockCycles(dut.clk, 12 * BIT * 2)
    rec.running = False
    got, starts = uart_decode(rec.samples, BIT)
    assert got == data, f"decoded {[hex(v) for v in got]}"
    for s in starts:                                  # edges inside each frame
        frame_edges = [e for e in edge_times(rec.samples) if s <= e < s + 9 * BIT]
        assert all((e - s) % BIT == 0 for e in frame_edges), "edge off the bit grid"


@cocotb.test()
async def test_uart_rx(dut):
    # One host poll over SPI takes ~1400 clocks, so a byte must take longer than that
    # (at 115200 baud a byte is ~5700 clocks). BIT = 200 gives 2200 clocks per byte.
    host = await reset(dut)
    BIT = 200
    data = [0x00, 0x5A, 0xFF, 0x81]
    host.set_ui(UI3, 1)
    await setup_uart_rx(host, 2, UI3, BIT)
    await host.start(0b0100)
    cocotb.start_soon(uart_drive(dut, host, UI3, data, BIT))
    got = [v & 0xFF for v in await host.drain(2, len(data))]
    assert got == data, f"received {[hex(v) for v in got]}"


@cocotb.test()
async def test_spi_host_loopback(dut):
    host = await reset(dut)
    data = [0xA5, 0x3C, 0x01, 0xFE]
    mosi_rec, sck_rec = PinRecorder(dut, UO1), PinRecorder(dut, UO2)
    cocotb.start_soon(mosi_rec.run())
    cocotb.start_soon(sck_rec.run())

    async def loopback():                              # wire MOSI (uo1) to MISO (ui4)
        while True:
            await RisingEdge(dut.clk)
            host.set_ui(UI4, (int(dut.uo_out.value) >> 1) & 1)
    cocotb.start_soon(loopback())

    await setup_spi(host, 1, UO1, UO2, UI4, half=8)
    await host.start(0b0010)
    got = []
    for d in data:                     # full duplex: read each byte back as it is sent
        await host.push(1, d << 24)
        got += [v & 0xFF for v in await host.drain(1, 1)]
    await ClockCycles(dut.clk, 200)
    mosi_rec.running = sck_rec.running = False
    assert spi_decode(mosi_rec.samples, sck_rec.samples) == data
    assert got == data, f"looped back {[hex(v) for v in got]}"


@cocotb.test()
async def test_spi_modes_1_2_3(dut):
    """CPOL/CPHA are firmware: mode 0 above, modes 1-3 here (two programs, one constant)."""
    for mode in (1, 2, 3):
        host = await reset(dut)
        data = [0xA5, 0x3C]
        mosi_rec, sck_rec = PinRecorder(dut, UO1), PinRecorder(dut, UO2)
        cocotb.start_soon(mosi_rec.run())
        cocotb.start_soon(sck_rec.run())

        async def loopback():
            while True:
                await RisingEdge(dut.clk)
                host.set_ui(UI4, (int(dut.uo_out.value) >> 1) & 1)
        lb = cocotb.start_soon(loopback())
        await setup_spi(host, 1, UO1, UO2, UI4, half=8, mode=mode)
        await host.start(0b0010)
        got = []
        for d in data:
            await host.push(1, d << 24)
            got += [v & 0xFF for v in await host.drain(1, 1)]
        await ClockCycles(dut.clk, 100)
        mosi_rec.running = sck_rec.running = False
        lb.cancel()
        cpol = mode >> 1
        sck, mosi = sck_rec.samples, mosi_rec.samples
        t0 = sck.index(cpol) if cpol else 0            # SCK reaches its idle level first
        assert sck[-1] == cpol, f"mode {mode}: SCK idles at {sck[-1]}"
        assert spi_decode(mosi[t0:], sck[t0:], cpol=cpol, cpha=mode & 1) == data, f"mode {mode}"
        assert got == data, f"mode {mode}: looped back {[hex(v) for v in got]}"
        dut._log.info(f"SPI mode {mode}: {len(data)} bytes, decoded on the right edge")


# (name, width, poly, init, refin, refout, xorout, check) - check values from the CRC catalogue
CRC_CASES = [
    ("CRC-32/ISO-HDLC", 32, 0x04C11DB7, 0xFFFFFFFF, 1, 1, 0xFFFFFFFF, 0xCBF43926),
    ("CRC-16/IBM-3740", 16, 0x1021, 0xFFFF, 0, 0, 0x0000, 0x29B1),
    ("CRC-15/CAN", 15, 0x4599, 0x0000, 0, 0, 0x0000, 0x059E),
    ("CRC-5/USB", 5, 0x05, 0x1F, 1, 1, 0x1F, 0x19),
]


@cocotb.test()
async def test_crc_catalogue_parallel_engines(dut):
    """Four standard CRCs from one program, run on all engines at once (in batches)."""
    msg = b"123456789"
    host = await reset(dut)
    neng = (await host.read(0x0B)) & 0xF
    for first in range(0, len(CRC_CASES), neng):
        batch = CRC_CASES[first:first + neng]
        for eng, (_, w, poly, init, refin, refout, xo, _) in enumerate(batch):
            await host.load(eng, prog("crc/crc_bytes.tas", COUNT=len(msg) - 1))
            await host.config(eng, shift=shiftcfg(out_right=refin), cpoly=poly, cinit=init,
                              ccfg=(w - 1) | refout << 5, cxor=xo)
        mask = (1 << len(batch)) - 1
        await host.start(mask)
        for byte in msg:
            for eng, case in enumerate(batch):
                await host.push(eng, byte if case[4] else byte << 24)
        for eng, (name, *_, check) in enumerate(batch):
            got = await host.pop(eng)
            assert got == check, f"{name}: got {got:#x}, expected {check:#x}"
        await host.start(0)


@cocotb.test()
async def test_line_codes(dut):
    """Six line codings from one RTL block, chosen only by a 16-bit table."""
    rng = random.Random(7)
    for code in ("nrz", "nrzi", "manchester", "diffman", "bmc", "miller"):
        host = await reset(dut)
        words = [rng.getrandbits(32) for _ in range(2)]
        bits = [(w >> k) & 1 for w in words for k in range(32)]
        div = 3                                        # 10BASE-T: 50 ns chips = 3 clocks at 60 MHz
        rec = PinRecorder(dut, UO3)
        cocotb.start_soon(rec.run())
        await host.load(0, prog("line/stream.tas"))
        await host.config(0, shift=shiftcfg(out_right=1, autopull=1, pull_th=32),
                          lc=lccfg(code, UO3), lcdiv=div, mask=1 << UO3)
        for w in words:
            await host.push(0, w)
        await host.start(0b0001)
        await ClockCycles(dut.clk, 64 * 2 * div + 200)
        rec.running = False
        expected = [c for c in ref_line(bits, code) for _ in range(div)]
        assert contains(rec.samples, expected), f"{code}: line output does not match reference"
        dut._log.info(f"{code}: {len(bits)} bits matched the reference encoder")


@cocotb.test()
async def test_usb_stuffing_nrzi_crc_tap(dut):
    """USB-style chain: bit stuffing (0 after six 1s) + NRZI + CRC16 over data bits only."""
    host = await reset(dut)
    words = [0xFFFF00FF, 0x7E7EFFFF]
    bits = [(w >> k) & 1 for w in words for k in range(32)]
    div = 5                                            # USB full speed: 12 Mb/s = 5 clocks at 60 MHz
    rec = PinRecorder(dut, UO3)
    cocotb.start_soon(rec.run())
    await host.load(0, prog("line/stream.tas"))
    await host.config(0, shift=shiftcfg(out_right=1, autopull=1, pull_th=32),
                      lc=lccfg("nrzi", UO3, idle=1, crc_tap=1, stuff_n=6, stuff_mode=0),
                      lcdiv=div, mask=1 << UO3, cpoly=0x8005, cinit=0xFFFF, ccfg=15, cxor=0)
    for w in words:
        await host.push(0, w)
    await host.start(0b0001)
    await ClockCycles(dut.clk, 80 * div + 200)
    rec.running = False
    wire = stuff(bits, 6, 0)
    expected = [c for c in ref_line(wire, "nrzi", start_level=1) for _ in range(div)]
    assert len(wire) > len(bits), "test data should force stuffing"
    assert contains(rec.samples, expected), "stuffed NRZI stream does not match reference"
    got = await host.read(0x10 + 0xE)
    assert got == crc_bits(bits, 16, 0x8005, 0xFFFF), "CRC tap must see data bits only"


@cocotb.test()
async def test_can_style_stuffing(dut):
    """CAN-style stuffing: complement after five equal bits, NRZ."""
    host = await reset(dut)
    words = [0x0000001F, 0xFFE00000]
    bits = [(w >> k) & 1 for w in words for k in range(32)]
    rec = PinRecorder(dut, UO3)
    cocotb.start_soon(rec.run())
    await host.load(0, prog("line/stream.tas"))
    await host.config(0, shift=shiftcfg(out_right=1, autopull=1, pull_th=32),
                      lc=lccfg("nrz", UO3, idle=1, stuff_n=5, stuff_mode=1), lcdiv=4,
                      mask=1 << UO3)
    for w in words:
        await host.push(0, w)
    await host.start(0b0001)
    await ClockCycles(dut.clk, 90 * 4 + 200)
    rec.running = False
    expected = [c for c in ref_line(stuff(bits, 5, 1), "nrz") for _ in range(4)]
    assert contains(rec.samples, expected), "CAN-style stuffed stream does not match reference"


@cocotb.test()
async def test_three_protocols_concurrently(dut):
    """Tier 1 at once: UART TX (engine 0), SPI host (engine 1), UART RX (engine 2)."""
    host = await reset(dut)
    BIT = 24
    tx_data, spi_data, rx_data = [0x12, 0xEF], [0x96, 0x0F], [0xC3, 0x7E]
    uart_rec = PinRecorder(dut, UO1)
    mosi_rec, sck_rec = PinRecorder(dut, UO4), PinRecorder(dut, UO5)
    for r in (uart_rec, mosi_rec, sck_rec):
        cocotb.start_soon(r.run())
    host.set_ui(UI3, 1)
    await setup_uart_tx(host, 0, UO1, BIT)
    await setup_spi(host, 1, UO4, UO5, UI5, half=8)
    await setup_uart_rx(host, 2, UI3, BIT)
    await host.start(0b0111)
    for d in tx_data:
        await host.push(0, d)
    for d in spi_data:
        await host.push(1, d << 24)
    await uart_drive(dut, host, UI3, rx_data, BIT)
    await ClockCycles(dut.clk, 600)
    for r in (uart_rec, mosi_rec, sck_rec):
        r.running = False
    assert uart_decode(uart_rec.samples, BIT)[0] == tx_data
    assert spi_decode(mosi_rec.samples, sck_rec.samples) == spi_data
    assert [await host.pop(2) & 0xFF for _ in rx_data] == rx_data


@cocotb.test()
async def test_reprogram_one_engine_while_others_run(dut):
    """Reprogramming in the field, the competition's main criterion: engine 1 is loaded three
    times over the host link (SPI mode 0 host, then a UART transmitter, then SPI mode 3) with no
    chip reset (stop, load, flush the FIFOs, restart), while engine 0 keeps sending UART bytes
    and engine 2 keeps receiving them.
    Engine 0's edges stay on its bit grid through every reload, engine 2 loses nothing, and
    each of engine 1's three protocols decodes correctly on the same two pins."""
    host = await reset(dut)
    BIT0, BIT1, BIT2 = 24, 30, 200
    uart0 = PinRecorder(dut, UO1)
    pin_a, pin_b = PinRecorder(dut, UO4), PinRecorder(dut, UO5)
    for r in (uart0, pin_a, pin_b):
        cocotb.start_soon(r.run())
    host.set_ui(UI3, 1)
    await setup_uart_tx(host, 0, UO1, BIT0)
    await setup_uart_rx(host, 2, UI3, BIT2)
    await setup_spi(host, 1, UO4, UO5, UI5, half=8)
    await host.start(0b0111)
    rx_data = [0xC3, 0x7E, 0x01, 0xFE]                 # 4 bytes: engine 2's RX FIFO holds 4 words
    feeder = cocotb.start_soon(uart_drive(dut, host, UI3, rx_data, BIT2))
    sent0 = []

    async def tick0(byte):                              # engine 0 keeps working between steps
        sent0.append(byte)
        await host.push(0, byte)

    # 1: SPI mode 0
    await tick0(0x11)
    spi_a = [0x96, 0x0F]
    for d in spi_a:
        await host.push(1, d << 24)
    await ClockCycles(dut.clk, 400)
    cut1 = len(pin_a.samples)

    # 2: stop engine 1 only, load a UART transmitter into it, restart it (engines 0 and 2 run on)
    await tick0(0x22)
    await host.write(R_CTRL, 0b101)
    await setup_uart_tx(host, 1, UO4, BIT1)
    await tick0(0x33)
    await host.write(R_CTRL, (0b010 << 16) | (0b010 << 8) | 0b111)   # flush, restart, run
    uart_b = [0x5A, 0xE1]
    for d in uart_b:
        await host.push(1, d)
    await ClockCycles(dut.clk, 12 * BIT1 * 2)
    cut2 = len(pin_a.samples)

    # 3: again, SPI mode 3 this time (clock idles high)
    await tick0(0x44)
    await host.write(R_CTRL, 0b101)
    # the flush at the last reload removed the two words SPI mode 0 left in engine 1's RX FIFO
    assert (await host.read(ereg(1, E_STATUS)) >> 15) & 7 == 0
    await setup_spi(host, 1, UO4, UO5, UI5, half=8, mode=3)
    await tick0(0x55)
    await host.write(R_CTRL, (0b010 << 16) | (0b010 << 8) | 0b111)   # flush, restart, run
    spi_c = [0xA5, 0x3C]
    for d in spi_c:
        await host.push(1, d << 24)
    await ClockCycles(dut.clk, 400)
    await tick0(0x66)
    await feeder
    await ClockCycles(dut.clk, 12 * BIT2)
    for r in (uart0, pin_a, pin_b):
        r.running = False

    # engine 1: three protocols on the same pins
    a, b = pin_a.samples, pin_b.samples
    assert spi_decode(a[:cut1], b[:cut1]) == spi_a
    assert uart_decode(a[cut1:cut2], BIT1)[0] == uart_b
    assert b[-1] == 1, "mode 3: SCK idles high"
    assert spi_decode(a[cut2:], b[cut2:], cpol=1, cpha=1) == spi_c
    # engine 0: every byte, every edge on the bit grid, through both reloads
    got, starts = uart_decode(uart0.samples, BIT0)
    assert got == sent0, [hex(v) for v in got]
    for s in starts:
        frame_edges = [e for e in edge_times(uart0.samples) if s <= e < s + 9 * BIT0]
        assert all((e - s) % BIT0 == 0 for e in frame_edges), "engine 0 edge off the bit grid"
    # engine 2: nothing lost
    assert [v & 0xFF for v in await host.drain(2, len(rx_data))] == rx_data
