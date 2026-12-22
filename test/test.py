# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
#
# Bring-up tests: host SPI register interface, timebase, GPIO, program memory.

import cocotb
from cocotb.triggers import ClockCycles

from tessera_host import (E_RX, E_STATUS, E_TX, R_CTRL, R_IMEM_ADDR, R_IMEM_DATA, ereg, prog,
                          R_ID, R_VERSION, R_TIME, R_SCRATCH, R_GPIO_OUT, R_GPIO_OE, R_GPIO_IN,
                          R_CAPS, SCK_HALF, reset)

ID_VALUE = 0x54455331
VERSION_VALUE = 0x00000006


@cocotb.test()
async def test_id_and_version(dut):
    host = await reset(dut)
    assert await host.read(R_ID) == ID_VALUE
    assert await host.read(R_VERSION) == VERSION_VALUE
    caps = await host.read(R_CAPS)
    assert caps & 0xF == 3, "expected 3 engines"
    assert (caps >> 8) & 0xF in (4, 8), "program address bits"
    assert (caps >> 16) & 1 == 1, "host SPI v2 status byte"
    assert (caps >> 12) & 0xF == 4, "engine 0: 16-word RX FIFO"
    assert (caps >> 20) & 0xF == 2, "engines 1 and 2: 4-word RX FIFOs"
    assert (caps >> 17) & 1 == 1, "quad host link"


@cocotb.test()
async def test_quad_host_link(dut):
    """Quad host link (VERSION 5): HOSTCFG[0] switches the next frames to 4 lanes (ui2/5/6/7 in,
    uo0/5/6/7 out): register reads and writes, the status byte, gated push and pop, and the
    switch back to one lane. uo7:5 belong to the host while it is on, and idle low."""
    from tessera_host import R_HOSTCFG
    host = await reset(dut)
    await host.set_quad(True)
    assert await host.read(R_HOSTCFG) == 1
    assert await host.read(R_ID) == ID_VALUE and host.last_status == 0b10_10_10_01
    for v in (0xDEADBEEF, 0x0F0F0F0F, 0xF0F0F0F0, 0x12345678, 0x80000001, 0):
        await host.write(R_SCRATCH, v)
        assert await host.read(R_SCRATCH) == v
    assert int(dut.uo_out.value) & 0xE1 == 0, "lanes idle low while CS_N is high"
    # echo program: pull, mov isr osr, push
    await host.write(R_IMEM_ADDR, 0 << 8)
    from tessera.asm import assemble
    for w in assemble("top: pull block\n mov isr, osr\n push block\n jmp top"):
        await host.write(R_IMEM_DATA, w)
    await host.write(R_CTRL, 0x101)
    words = [0xA5A5_0000 + i for i in range(18)]   # 16 in the RX FIFO, 2 in the TX FIFO
    for w in words:
        await host.push(0, w)
    assert await host.drain(0, 18) == words
    ok, _ = await host.try_pop(0)
    assert not ok, "RX FIFO empty: the quad frame's status byte says so"
    await host.set_quad(False)
    assert await host.read(R_HOSTCFG) == 0 and await host.read(R_SCRATCH) == 0


@cocotb.test()
async def test_scratch_write_read(dut):
    host = await reset(dut)
    for value in (0xDEADBEEF, 0x00000000, 0xFFFFFFFF, 0x12345678, 0x80000001):
        await host.write(R_SCRATCH, value)
        got = await host.read(R_SCRATCH)
        assert got == value, f"scratch: wrote {value:#010x}, read {got:#010x}"


@cocotb.test()
async def test_timebase_counts(dut):
    host = await reset(dut)
    t0 = await host.read(R_TIME)
    t1 = await host.read(R_TIME)
    frame_clocks = (1 + 80 + 1 + 4) * SCK_HALF
    assert t1 > t0
    assert abs((t1 - t0) - frame_clocks) <= 8, f"timebase delta {t1 - t0}, expected ~{frame_clocks}"


@cocotb.test()
async def test_gpio_bringup(dut):
    host = await reset(dut)
    # pin vector: [15:9] -> uo_out[7:1], [23:16] -> uio
    await host.write(R_GPIO_OUT, (0xA5 << 16) | (0x55 << 9))
    await host.write(R_GPIO_OE, 0xF0 << 16)
    await ClockCycles(dut.clk, 3)
    assert int(dut.uio_out.value) == 0xA5
    assert int(dut.uio_oe.value) == 0xF0
    assert (int(dut.uo_out.value) >> 1) == 0x55
    dut.uio_in.value = 0x0C
    await ClockCycles(dut.clk, 4)
    gpio_in = await host.read(R_GPIO_IN)
    assert (gpio_in >> 16) & 0xFF == 0x0C


@cocotb.test()
async def test_miso_idle_low(dut):
    await reset(dut)
    assert int(dut.uo_out.value) & 1 == 0, "MISO must be low while CS_N is high"


@cocotb.test()
async def test_host_status_byte(dut):
    """Host SPI v2: every frame returns a status byte on MISO during the command byte:
    per engine {TX space, RX data}, then 0b01. It is captured when CS_N falls, so a push or pop
    learns from its own frame whether the FIFO had room or data."""
    host = await reset(dut)
    await host.read(R_ID)
    assert host.last_status == 0b10_10_10_01, f"{host.last_status:#010b}"
    # an engine that echoes TX words to RX: pull, mov isr osr, push
    await host.write(R_IMEM_ADDR, 0 << 8)
    from tessera.asm import assemble
    for w in assemble("top: pull block\n mov isr, osr\n push block\n jmp top"):
        await host.write(R_IMEM_DATA, w)
    for v in (0x11, 0x22):                         # engine stopped: the 2-deep TX FIFO fills
        await host.write(ereg(0, E_TX), v)
        assert Host_tx(host.last_status), "TX FIFO had room"
    await host.write(ereg(0, E_TX), 0x33)
    assert not Host_tx(host.last_status), "TX FIFO full: this push was dropped, and the host knows"
    ok, _ = await host.try_pop(0)
    assert not ok, "RX FIFO empty: the pop frame says so"
    await host.write(R_CTRL, 0x101)                # start engine 0
    await ClockCycles(dut.clk, 40)
    got = []
    for _ in range(6):
        ok, v = await host.try_pop(0)
        if ok:
            got.append(v)
    assert got == [0x11, 0x22], [hex(g) for g in got]
    assert await host.read(ereg(0, E_STATUS)) >> 15 & 7 == 0
    assert host.last_status & 0b01000000 == 0, "RX now empty"


def Host_tx(st):
    return (st >> 7) & 1


@cocotb.test()
async def test_host_spi_fastest_sck(dut):
    """1000 scratch write/read pairs with random data at SCK = clk/8 (7.5 MHz at 60 MHz),
    the v2 limit, whatever TESSERA_SCK_HALF the rest of the run uses."""
    import random

    import tessera_host
    host = await reset(dut)
    old = tessera_host.SCK_HALF
    tessera_host.SCK_HALF = 4
    try:
        rng = random.Random(7)
        for _ in range(1000):
            v = rng.getrandbits(32)
            await host.write(R_SCRATCH, v)
            assert host.last_status & 3 == 1
            got = await host.read(R_SCRATCH)
            assert got == v, f"{v:#010x} -> {got:#010x}"
        assert await host.read(R_ID) == ID_VALUE
    finally:
        tessera_host.SCK_HALF = old


@cocotb.test()
async def test_rx_fifo_depths(dut):
    """Engine 0's RX FIFO holds 16 words, engines 1 and 2 hold 4 (21 Dec 2026): an echo program
    on each moves pushed words into RX until it is full; then it holds one more (blocked on push)
    and the TX FIFO fills (2 more)."""
    from tessera.asm import assemble
    host = await reset(dut)
    prog = assemble("top: pull block\n mov isr, osr\n push block\n jmp top")
    for e in range(3):
        await host.write(R_IMEM_ADDR, e << 8)
        for w in prog:
            await host.write(R_IMEM_DATA, w)
    await host.write(R_CTRL, 0x107)
    for e, depth in ((0, 16), (1, 4), (2, 4)):
        sent = 0
        for i in range(depth + 4):
            # one frame per word: the status byte says whether the push landed (TX had room)
            await host.write(ereg(e, E_TX), 0x5000_0000 + 0x100 * e + i)
            if not host.tx_space(host.last_status, e):
                break
            sent += 1
            await ClockCycles(dut.clk, 40)
        assert sent == depth + 3, (e, sent)         # + 2 in TX + 1 held by the engine (OSR)
        assert await host.drain(e, sent) == [0x5000_0000 + 0x100 * e + i for i in range(sent)]


@cocotb.test()
async def test_rx_overflow_flag(dut):
    """STATUS[28]: a non-blocking push into a full RX FIFO loses its word and sets a sticky flag,
    so the host can tell that data was lost; a blocking push never loses a word and never sets
    it; restart clears it. CTRL[19:16] empties an engine's FIFOs (used between the two halves:
    the first program's leftover words must not reach the second program's reader)."""
    from tessera.asm import assemble
    host = await reset(dut)
    for kind, lost in (("noblock", 1), ("block", 0)):
        await host.write(R_CTRL, 0b010 << 16)             # stop engine 1 and empty its FIFOs
        assert (await host.read(ereg(1, E_STATUS)) >> 15) & 7 == 0, "flush empties the RX FIFO"
        await host.write(R_IMEM_ADDR, 1 << 8)
        for w in assemble(f"set x, 0\ntop: add x, 1\n mov isr, x\n push {kind}\n jmp top"):
            await host.write(R_IMEM_DATA, w)
        await host.write(R_CTRL, (0b010 << 8) | 0b010)
        await ClockCycles(dut.clk, 200)                    # far more than 4 pushes
        st = await host.read(ereg(1, E_STATUS))
        assert (st >> 28) & 1 == lost, (kind, hex(st))
        assert (st >> 15) & 7 == 4, "engine 1's RX FIFO is full (4 words)"
        assert await host.drain(1, 4) == [1, 2, 3, 4], "the first 4 words are kept in order"
        if lost:
            await ClockCycles(dut.clk, 50)
            assert (await host.read(ereg(1, E_STATUS)) >> 28) & 1 == 1, "sticky"
            await host.write(R_CTRL, (0b010 << 8) | 0b000)   # restart, stopped
            assert (await host.read(ereg(1, E_STATUS)) >> 28) & 1 == 0, "restart clears it"
