# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""The chip receiving on a real pin, with one jumper: DMX512, infrared, MIDI, a bit rate nobody gave, and line codes
it has to name first.

    python loopback.py --port /dev/ttyACM0 --mhz 60 --jumper-in 5
    python loopback.py --model                  # chip model (CI)

Wire: the jumper of smoke.py --jumper: uo[1] (pin 5) to ui[N] of --jumper-in (default 5, pin 11).

Checks, then writes loopback_report.md. Engine 1 sends, engine 0 receives through the jumper:
  DMX512         packets of 12 random slots
  NEC infrared   frames as a receiver module gives them (no carrier, active low). The sender is not our NEC
                 transmitter but a waveform written out here from the format
  MIDI           random note messages
  bit rate       Manchester at rates the receiver is not told: it measures the preamble and sets itself
  line codes     every code of test/test_atlas.py: engine 0 stamps 48 edges into its memory, tessera.identify names
                 the table from them and 12 known bits, engine 0 reloads with it and reads a second frame
Sender and receiver are both ours, so this proves pins, programs and tables, not another maker's part."""

import argparse
import csv
import gzip
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..", "..", "..")
sys.path[:0] = [os.path.join(HERE, "..", "bringup"), os.path.join(ROOT, "atlas")]

import smoke  # noqa: E402  (also puts the SDK on the path)
from classify import NAMED, find_table  # noqa: E402
from smoke import check, clear  # noqa: E402
from tessera import Tessera, TesseraError  # noqa: E402
from tessera.identify import identify  # noqa: E402
from tessera.protocols import (AutoRateRx, DmxRx, DmxTx, EdgeBurst, LineRx, LineTx, MidiIn, MidiOut,  # noqa: E402
                               NecRx)
from tessera.regs import ui, uo  # noqa: E402

OUT = uo(1)
LONG = 80_000                                   # polls: longer than any frame here, less than the serial port's 1 s
UNNAMED = [("no name, table 0x1537", 0x1537, 3, 1), ("no name, table 0x3553", 0x3553, 4, 0)]
KNOWN = [1, 0, 1, 1, 0, 0, 1, 0, 1, 1, 1, 0]


def words_of(bits):
    bits = bits + [0] * (-len(bits) % 32)
    return [sum(b << i for i, b in enumerate(bits[w:w + 32])) for w in range(0, len(bits), 32)]


def dmx(dev, pin, rng, n):
    clear(dev, 0, 1, 2)
    tx = DmxTx(dev, 1, OUT)
    dev.wait(20_000)                            # the line rests high before the receiver starts
    DmxRx(dev, 0, pin)
    good = 0
    for _ in range(n):
        slots = rng.randbytes(12)
        tx.send(slots)
        good += DmxRx.packets(dev.drain(0, 14, tries=LONG)) == [(0, slots, 0)]
    check("DMX512", good == n, f"{good} of {n} packets of 12 slots right")


def nec(dev, pin, rng, n):
    clear(dev, 0, 1, 2)
    unit = round(dev.clock_hz * 562.5e-6)
    LineTx(dev, 1, OUT, code="nrz", chip_clocks=unit, idle=1)._start()
    dev.wait(20_000)
    NecRx(dev, 0, pin)
    good = 0
    for _ in range(n):
        addr, cmd = rng.randrange(256), rng.randrange(256)
        data = addr | (addr ^ 0xFF) << 8 | cmd << 16 | (cmd ^ 0xFF) << 24
        wave = [0] * 16 + [1] * 8               # leader: 9 ms low, 4.5 ms high
        for i in range(32):
            wave += [0] + [1] * (3 if data >> i & 1 else 1)
        wave += [0] + [1] * 20
        wave += [1] * (-len(wave) % 32)
        dev.push_all(1, words_of(wave))
        good += NecRx.decode(dev.drain(0, 1, tries=LONG)[0]) == (addr, cmd, True)
        dev.wait(12 * unit)
    check("NEC infrared", good == n, f"{good} of {n} frames right")


def midi(dev, pin, rng, n):
    clear(dev, 0, 1, 2)
    tx = MidiOut(dev, 1, OUT)
    dev.wait(20_000)
    rx = MidiIn(dev, 0, pin)
    good = 0
    for _ in range(n):
        m = (0x90 | rng.randrange(16), rng.randrange(128), rng.randrange(128))
        tx.write(m)
        got = bytes(w & 0xFF for w in dev.drain(rx.eng, 3, tries=LONG))
        good += got == bytes(m)
    check("MIDI", good == n, f"{good} of {n} messages right at 31,250 baud")


def rates(dev, pin, rng):
    for chip in (12, 25, 100, 400):
        clear(dev, 0, 1, 2)
        LineTx(dev, 1, OUT, chip_clocks=chip)._start()
        dev.wait(20_000)                        # the line at rest first: its last edge would be timed as preamble
        AutoRateRx(dev, 0, pin)
        payload = [0, 0xD5AA0000 | rng.randrange(1 << 16), rng.getrandbits(32)]     # zeros: the preamble
        dev.push_all(1, payload)
        got = dev.drain(0, 3, tries=LONG)
        bits = [w >> k & 1 for w in got[1:] for k in range(32)]
        want = [w >> k & 1 for w in payload[1:] for k in range(32)]
        ok = got[0] == chip and any(bits[i:i + 40] == want[:40] for i in range(25))
        check(f"bit rate not given, {dev.clock_hz / chip / 1e6:g} Mchip/s", ok,
              f"measured {got[0]} clocks per chip, sent at {chip}")


def codes(dev, pin, rng, chip):
    with gzip.open(os.path.join(ROOT, "docs", "atlas", "atlas.csv.gz"), "rt") as f:
        rows = {(int(r["k"]), r["mode"] == "toggle", int(r["table"], 16)): r for r in csv.DictReader(f)}
    todo = [(name, table, k, toggle) for name, k, ref, _ in NAMED for toggle, table in find_table(k, ref)] + UNNAMED
    for name, table, k, toggle in todo:
        row = rows[k, bool(toggle), table]
        if row["cls"] not in "AB":                      # cannot carry any data
            continue
        clear(dev, 0, 1, 2)
        idle, start = int(row["idle"]), [] if row["start"] == "none" else [int(row["start"])]
        LineTx(dev, 1, OUT, code=(table, k, int(toggle)), chip_clocks=chip, idle=idle)._start()  # line at rest
        cap = EdgeBurst(dev, 0, pin, idle=idle, n=48)
        sent = start + KNOWN + [rng.randrange(2) for _ in range(96 - len(start) - len(KNOWN))]
        dev.push_all(1, words_of(sent))            # in one command: a USB trip per word would leave gaps
        try:
            edges = cap.read(tries=LONG)
        except TesseraError as e:
            check(name, False, f"edges: {e}")
            continue
        found = identify(edges, cap.first_level, known=start + KNOWN)
        if not found:
            check(name, False, "no table explains the edges")
            continue
        b = found[0]
        same = (b["table"], b["k"], b["toggle"]) == (table, k, int(toggle))
        reads = b["bits"] == sent[:len(b["bits"])]
        clear(dev, 0, 1)
        LineTx(dev, 1, OUT, code=(table, k, int(toggle)), chip_clocks=chip, idle=idle)._start()
        rx = LineRx(dev, 0, pin, code=(b["table"], b["k"], b["toggle"]), chip_clocks=round(b["period"]),
                    idle=idle, align=b["align"], eof_n=min(15, int(row["max_run"]) + 2))
        second = words_of(start + [rng.randrange(2) for _ in range(96 - len(start))])
        dev.push_all(1, second)
        try:
            got = dev.drain(rx.eng, 2, tries=LONG)
        except TesseraError as e:
            got = [str(e)]
        check(name, same and reads and got == second[:2],
              f"found table 0x{b['table']:04x}, {b['k']} chips per bit, {b['period']:.2f} clocks per chip "
              f"(sent 0x{table:04x}, {k}, {chip}); second frame right: {got == second[:2]}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--mhz", type=float, default=60.0)
    ap.add_argument("--jumper-in", type=int, default=5, metavar="N", help="the ui[N] the jumper lands on")
    ap.add_argument("--only", nargs="*", default=["dmx", "nec", "midi", "rates", "codes"])
    ap.add_argument("--report", default="loopback_report.md")
    a = ap.parse_args()
    if not a.model and not a.port:
        ap.error("give --port or --model")
    pin = ui(a.jumper_in)
    if a.model:
        from tessera.bench import Bench, attach_model
        dev = Tessera()
        attach_model(Bench(), dev.model).net("jumper", [OUT, pin], push_pull=True)
    else:
        dev = Tessera.serial(a.port, clock_hz=int(a.mhz * 1e6), spi_hz=7_500_000)
    rng = random.Random(1)
    few = a.model
    todo = {"dmx": lambda: dmx(dev, pin, rng, 1 if few else 50), "nec": lambda: nec(dev, pin, rng, 1 if few else 20),
            "midi": lambda: midi(dev, pin, rng, 2 if few else 200), "rates": lambda: rates(dev, pin, rng),
            "codes": lambda: codes(dev, pin, rng, 24)}
    for name in a.only:
        todo[name]()
    clear(dev, 0, 1, 2)
    smoke.report(a.report, "Receiving through one jumper")
    sys.exit(0 if all(ok for _, ok, _ in smoke.results) else 1)


if __name__ == "__main__":
    main()
