# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
#
# Codes from the Line Code Atlas (docs/line-code-atlas.md) through the whole chip: engine 0
# sends on a pin with the code's 16-bit table, the pin is wired to an input, engine 1 receives
# with the same table. No program changes between codes: only the table, chips per bit, mode
# and the set-up the atlas lists for that table.
#
# The transmit pin is checked against the code's DEFINITION (a waveform written out in
# atlas/classify.py), and the table itself is found by searching for that waveform, so neither
# side of the check comes from the SDK's own table list.

import csv
import gzip
import os
import sys

import cocotb
from cocotb.triggers import ClockCycles, RisingEdge

from tessera_host import contains, lccfg, prog, reset, rxcfg, shiftcfg, to_bits, to_words

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "atlas"))
from classify import NAMED, find_table, wave  # noqa: E402

ATLAS = os.path.join(os.path.dirname(__file__), "..", "docs", "atlas", "atlas.csv.gz")
DIV = 12                                  # clocks per chip
PAYLOAD = b"Tessera!"                     # 64 bits

# Codings with no textbook name, picked by the atlas (table, chips per bit, mode).
UNNAMED = [(0x1537, 3, "toggle"), (0x3553, 4, "level")]


def atlas_rows():
    with gzip.open(ATLAS, "rt") as f:
        return {(int(r["k"]), r["mode"], int(r["table"], 16)): r for r in csv.DictReader(f)}


def cases():
    rows = atlas_rows()
    out = []
    for name, k, ref, _used in NAMED:
        for toggle, table in find_table(k, ref):
            row = rows[(k, "toggle" if toggle else "level", table)]
            if row["cls"] in "AB":                     # carries any data
                out.append((name, table, k, toggle, row, ref))
    for table, k, mode in UNNAMED:
        row = rows[(k, mode, table)]
        assert row["cls"] == "A" and not row["name"]
        toggle = int(mode == "toggle")
        out.append(("no name, table 0x%04x" % table, table, k, toggle, row,
                    lambda bits, lvl, t=table, kk=k, tg=toggle: wave(bits, t, kk, tg, lvl)))
    return out


async def one_code(dut, name, table, k, toggle, row, ref):
    host = await reset(dut)
    UO3, UI4 = 11, 4
    idle, align = int(row["idle"]), int(row["align"])
    code = (table, k, toggle)
    eof_n = min(15, int(row["max_run"]) + 2)

    # the bits on the wire: the start bit the atlas asks for (if any), the payload, then filler
    bits = ([] if row["start"] == "none" else [int(row["start"])]) + to_bits(PAYLOAD)
    bits += [(i >> 1) & 1 for i in range(96 - len(bits))]
    words = [sum(b << i for i, b in enumerate(bits[w * 32:w * 32 + 32])) for w in range(3)]

    pin = []

    async def wire():
        while True:
            await RisingEdge(dut.clk)
            v = (int(dut.uo_out.value) >> 3) & 1
            pin.append(v)
            host.set_ui(UI4, v)
    task = cocotb.start_soon(wire())

    await host.load(0, prog("line/stream.tas"))
    await host.config(0, shift=shiftcfg(out_right=1, autopull=1, pull_th=32),
                      lc=lccfg(code, UO3, idle=idle), lcdiv=DIV, mask=1 << UO3)
    await host.load(1, prog("rx/frame_rx.tas"))
    await host.config(1, shift=shiftcfg(in_right=1), lc=lccfg(code, 31, idle=idle),
                      lcdiv=DIV | rxcfg(UI4, align=align, eof_n=eof_n))
    await host.start(0b0001)                 # sender: line goes to its idle level and waits
    await ClockCycles(dut.clk, 20)
    await host.start(0b0011, restart_mask=0b0010)   # receiver: hunts for the first edge
    for w in words:
        await host.push(0, w)
    got = await host.drain(1, 2)
    await ClockCycles(dut.clk, 32 * k * DIV + 100)   # let the filler word leave the pin
    task.kill()

    want = words[:2]
    assert got == want, f"{name}: got {[hex(w) for w in got]}, sent {[hex(w) for w in want]}"
    chips = ref(bits, idle)                  # the waveform the definition gives
    assert contains(pin, [c for c in chips for _ in range(DIV)]), \
        f"{name}: the pin does not carry the waveform the definition gives"
    return len(pin)


@cocotb.test()
async def test_atlas_codes_through_the_chip(dut):
    """Every textbook code the atlas finds that carries any data, plus two codings with no
    name, sent by engine 0 and received by engine 1 with nothing changed but the table."""
    todo = cases()
    names = [c[0] for c in todo]
    for must in ("Biphase-space (FM0)", "Miller (delay code, MFM)", "Differential Manchester",
                 "Biphase-mark (FM, FM1)", "Pulse width 1/4 and 3/4"):
        assert must in names, f"{must} missing from the atlas cases"
    assert len(todo) >= 10
    for c in todo:
        await one_code(dut, *c)
        dut._log.info("atlas code ok: %s (table 0x%04x, K=%d, %s)", c[0], c[1], c[2],
                      "toggle" if c[3] else "level")


@cocotb.test()
async def test_atlas_check_catches_a_wrong_table(dut):
    """The same check with one chip of the table changed must fail (the check has teeth)."""
    rows = atlas_rows()
    name, k, ref, _ = next(n for n in NAMED if n[0] == "Biphase-space (FM0)")
    toggle, table = find_table(k, ref)[0]
    row = rows[(k, "toggle", table)]
    wrong = table ^ 0x0002                   # entry {0,0}, chip 1
    try:
        await one_code(dut, name, wrong, k, toggle, row, ref)
    except AssertionError:
        return
    raise AssertionError("a wrong table passed the atlas check")
