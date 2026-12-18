# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""The FPGA build (block-RAM program memories, Vaaman top level with its reset synchronizer)
runs the same host protocol and programs as the ASIC build."""

import os
import sys

import cocotb
from cocotb.triggers import ClockCycles

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "test"))
from tessera_host import (E_RX, R_CAPS, R_ID, R_SCRATCH, R_VERSION, ereg, pincfg, prog,  # noqa: E402
                          reset, shiftcfg)


async def fpga_reset(dut):
    host = await reset(dut)
    await ClockCycles(dut.clk, 8)            # the Vaaman top releases reset 4 clocks later
    return host


@cocotb.test()
async def test_fpga_id_caps(dut):
    host = await fpga_reset(dut)
    assert await host.read(R_ID) == 0x54455331
    assert await host.read(R_VERSION) == 3
    caps = await host.read(R_CAPS)
    assert caps & 0xF == 3 and (caps >> 8) & 0xF == 8 and (caps >> 16) & 1, hex(caps)
    assert host.last_status == 0b10101001


@cocotb.test()
async def test_fpga_full_program_memory(dut):
    """Every engine runs a program that fills its block RAM to word 253: 250 nops, then an echo
    loop at the end of memory, so fetch works across the whole inferred RAM."""
    host = await fpga_reset(dut)
    from tessera.asm import assemble
    # 250 nops then an echo loop: proves fetch across the whole block RAM
    words = assemble("\n".join(["nop"] * 250) + "\ntop: pull block\n mov isr, osr\n push block\n jmp top")
    assert len(words) == 254
    for eng in range(3):
        await host.write(0x08, eng << 8)
        for w in words:
            await host.write(0x09, w)
    await host.write(0x07, 0x707)
    for eng in range(3):
        await host.push(eng, 0xA5000000 | eng)
        got = await host.drain(eng, 1)
        assert got == [0xA5000000 | eng], [hex(g) for g in got]


@cocotb.test()
async def test_fpga_uart_loopback(dut):
    """UART at 3 Mbaud: engine 0 sends on uo[1], engine 1 receives on ui[3] (wired here like
    the bring-up jumper)."""
    host = await fpga_reset(dut)
    bit = 20
    await host.load(0, prog("uart/tx.tas", BIT=bit))
    await host.config(0, pin=pincfg(out_base=9, out_count=1, set_base=9, set_count=1),
                      shift=shiftcfg(out_right=1), mask=1 << 9)
    await host.load(1, prog("uart/rx.tas", BIT=bit))
    await host.config(1, pin=pincfg(in_base=3), shift=shiftcfg(in_right=1))

    async def jumper():
        while True:
            await ClockCycles(dut.clk, 1)
            v = (int(dut.uo_out.value) >> 1) & 1
            host.ui = (host.ui & ~(1 << 3)) | (v << 3)
            dut.ui_in.value = host.ui
    task = cocotb.start_soon(jumper())
    await host.start(0b001)                  # transmitter first: the line idles high
    await host.start(0b011, restart_mask=0b010)
    msg = b"Vaaman"
    got = []
    for b in msg:
        await host.push(0, b)
        got += await host.drain(1, 1)
    task.cancel()
    assert bytes(w & 0xFF for w in got) == msg
