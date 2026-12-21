# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
#
# "What code is this?" on the Verilog. Engine 1 sends a frame in a line code the rest of the
# test is not told. Engine 0 stamps every edge with the clock counter (capture/edges.tas).
# tessera.identify works out the chip time, the table, the alignment and the bits from the
# edge times and a known preamble. Then engine 0 is reloaded as a receiver with the table that
# was found, and reads a second frame correctly: capture, name it, speak it.

import random

import cocotb
from cocotb.triggers import ClockCycles, RisingEdge

from tessera_host import LINE_CODES, lccfg, prog, reset, rxcfg, shiftcfg

from tessera.identify import identify
from tessera.protocols import EdgeCapture

UO3, UI4 = 11, 4
CHIP = 400                                  # clocks per chip (150,000 chips per second)
PRE = [1, 0, 1, 1, 0, 0, 1, 0]


async def unknown_code(dut, secret_name, want_name):
    secret = LINE_CODES[secret_name]
    host = await reset(dut)

    async def wire():
        while True:
            await RisingEdge(dut.clk)
            host.set_ui(UI4, (int(dut.uo_out.value) >> 3) & 1)
    task = cocotb.start_soon(wire())

    rng = random.Random(len(secret_name))
    bits = PRE + [rng.randint(0, 1) for _ in range(56)]
    words = [sum(b << i for i, b in enumerate(bits[w * 32:w * 32 + 32])) for w in range(2)]

    await host.load(1, prog("line/stream.tas"))
    await host.config(1, shift=shiftcfg(out_right=1, autopull=1, pull_th=32),
                      lc=lccfg(secret, UO3), lcdiv=CHIP, mask=1 << UO3)
    await host.load(0, prog(EdgeCapture.program, FIRST=1))
    await host.config(0, **EdgeCapture.regs(UI4))
    await host.start(0b0010)                         # sender: line at rest
    await ClockCycles(dut.clk, 20)
    await host.start(0b0011, restart_mask=0b0001)    # edge capture
    for w in words:
        await host.push(1, w)

    edges, misses = [], 0
    while misses < 60:
        ok, v = await host.try_pop(0)
        if ok:
            edges.append(v)
            misses = 0
        else:
            misses += 1

    best = identify(edges, 1, known=PRE)[0]
    assert (best["table"], best["k"], best["toggle"]) == secret, best
    assert best["name"] == want_name and abs(best["period"] - CHIP) < 1
    assert best["bits"] == bits[:len(best["bits"])] and len(best["bits"]) >= 60

    # speak it: a receiver with the table that was found reads the next frame
    await host.start(0b0010, restart_mask=0)
    await host.load(0, prog("rx/frame_rx.tas"))
    await host.config(0, shift=shiftcfg(in_right=1),
                      lc=lccfg((best["table"], best["k"], best["toggle"]), 31, idle=best["idle"]),
                      lcdiv=round(best["period"]) | rxcfg(UI4, align=best["align"], eof_n=6))
    await host.start(0b0011, restart_mask=0b0001)
    second = [0x600DF00D | 1, 0x12345678]
    for w in second:
        await host.push(1, w)
    got = await host.drain(0, 2)
    task.kill()
    assert got == second, [hex(w) for w in got]
    dut._log.info("identified %s: table 0x%04x, K=%d, %s, %d clocks per chip, %d edges",
                  best["name"], best["table"], best["k"], "toggle" if best["toggle"] else "level",
                  round(best["period"]), len(edges))


@cocotb.test()
async def test_identify_fm0_then_receive_it(dut):
    """FM0 (the code RFID tags answer in): found from 90-odd edge times."""
    await unknown_code(dut, "fm0", "Biphase-space (FM0)")


@cocotb.test()
async def test_identify_miller_then_receive_it(dut):
    """Miller / MFM (floppy disks): its shortest gap is 2 chips, and it needs the previous
    bit, so the table has four different entries to find."""
    await unknown_code(dut, "miller", "Miller (delay code, MFM)")
