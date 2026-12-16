# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
#
# Bring-up tests: host SPI register interface, timebase, GPIO, program memory.

import cocotb
from cocotb.triggers import ClockCycles

from tessera_host import (R_ID, R_VERSION, R_TIME, R_SCRATCH, R_GPIO_OUT, R_GPIO_OE, R_GPIO_IN,
                          R_CAPS, SCK_HALF, reset)

ID_VALUE = 0x54455331
VERSION_VALUE = 0x00000002


@cocotb.test()
async def test_id_and_version(dut):
    host = await reset(dut)
    assert await host.read(R_ID) == ID_VALUE
    assert await host.read(R_VERSION) == VERSION_VALUE
    caps = await host.read(R_CAPS)
    assert caps & 0xF == 3, "expected 3 engines"
    assert (caps >> 8) & 0xF in (4, 8), "program address bits"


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
