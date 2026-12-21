#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Line Code Atlas: classify every coding the line coder can be given.

Inputs (made by `make` in this folder):
  rtl.csv   every coding run through the real Verilog coder and decoder (atlas.cpp)
  pred.csv  the same runs worked out from the written rules, with no Verilog (predict.c)

For each of the 139,808 distinct codings this script
  1. checks that the RTL and the prediction agree on every one of the 108 runs,
  2. works out properties that hold for ALL data, not only the test messages
     (can it be decoded, longest run without an edge, DC balance, edges per bit),
  3. gives the coding a class and, if it is a textbook code, its name,
and writes docs/atlas/atlas.csv.gz, docs/atlas/summary.json and docs/line-code-atlas.md.

`--check` recomputes everything and fails if summary.json would change.
"""

import argparse
import csv
import gzip
import io
import itertools
import json
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT_DIR = os.path.join(ROOT, "docs", "atlas")
REPORT = os.path.join(ROOT, "docs", "line-code-atlas.md")

FULL = 0x1FF          # all 9 messages
EDGY = 0x1FC          # the 7 messages that are not constant
EOF_CHIPS = 16        # more chips than this without an edge ends the frame (LC_DIV eof_n = 0)
INF = 10 ** 6


def entries(table, k):
    """{(prev, bit): [chip0, ...]} for a 16-bit table and K chips per bit."""
    return {(p, b): [(table >> (4 * (p << 1 | b) + i)) & 1 for i in range(k)]
            for p in (0, 1) for b in (0, 1)}


def symbol(ent, toggle, prev, bit, level):
    """Line levels of one symbol, starting from `level`."""
    out = []
    for c in ent[(prev, bit)]:
        level = level ^ c if toggle else c
        out.append(level)
    return out


def wave(bits, table, k, toggle, level=0):
    ent, prev, out = entries(table, k), 0, []
    for b in bits:
        s = symbol(ent, toggle, prev, b, level)
        out += s
        level, prev = s[-1], b
    return out


# ---------------------------------------------------------------- properties for all data

def analyse(table, k, toggle):
    ent = entries(table, k)
    decodable = ent[(0, 0)] != ent[(0, 1)] and ent[(1, 0)] != ent[(1, 1)]
    uses_prev = ent[(0, 0)] != ent[(1, 0)] or ent[(0, 1)] != ent[(1, 1)]

    # States are (previous bit, line level at the end of the previous symbol). The line starts
    # at an idle level of 0 or 1 with previous bit 0.
    start = [(0, 0), (0, 1)]
    reach, todo, trans = set(start), list(start), {}
    while todo:
        s = todo.pop()
        for b in (0, 1):
            w = symbol(ent, toggle, s[0], b, s[1])
            t = (b, w[-1])
            trans[(s, b)] = (t, w)
            if t not in reach:
                reach.add(t)
                todo.append(t)

    # Longest run of equal chips. run[s] = longest run that can end exactly at state s.
    run = {s: 0 for s in reach}
    longest = 0
    for _ in range(6):                       # 4 states: a run that still grows after 5 rounds loops
        new = dict(run)
        for (s, b), (t, w) in trans.items():
            cur, lvl = run[s], s[1]
            for c in w:
                cur = cur + 1 if c == lvl else 1
                lvl = c
                longest = max(longest, cur)
            new[t] = max(new[t], cur)
        if new == run:
            break
        run = new
    else:
        longest = INF

    # Edges per bit (the edge at the symbol boundary counts for the symbol it starts).
    min_edges = min(sum(1 for i, c in enumerate(w) if c != (w[i - 1] if i else s[1]))
                    for (s, b), (t, w) in trans.items())

    # DC balance: the running sum of (+1 high, -1 low) stays bounded for all data exactly when
    # every state can be given a fixed sum (a potential) that every transition respects.
    pot, ok, lo, hi = {}, True, 0, 0
    for s0 in start:
        if s0 in pot:
            continue
        pot[s0] = 0
        stack = [s0]
        while stack and ok:
            s = stack.pop()
            for b in (0, 1):
                t, w = trans[(s, b)]
                acc = pot[s]
                for c in w:
                    acc += 1 if c else -1
                    lo, hi = min(lo, acc), max(hi, acc)
                if t not in pot:
                    pot[t] = acc
                    stack.append(t)
                elif pot[t] != acc:
                    ok = False
    dc = ok
    swing = hi - lo if ok else INF

    # Start of frame: the first edge must be the start of chip a of the first symbol
    # (a = 0, or 1 with the receiver's align bit; K = 1 has only chip 0).
    def first_edge(bit, idle):
        w = symbol(ent, toggle, 0, bit, idle)
        for i, c in enumerate(w):
            if c != (w[i - 1] if i else idle):
                return i
        return None

    allowed = (0,) if k == 1 else (0, 1)
    no_start = any(first_edge(0, i) == first_edge(1, i) and first_edge(0, i) in allowed
                   for i in (0, 1))
    with_start = any(first_edge(s, i) in allowed for s in (0, 1) for i in (0, 1))
    return dict(decodable=decodable, uses_prev=uses_prev, max_run=longest, min_edges=min_edges,
                dc=dc, swing=swing, no_start=no_start, with_start=with_start)


def classify(a):
    """A: any data, no start bit.  B: any data after one start bit.
    C: decodable, but some data has runs longer than the receiver waits (needs bit stuffing
       or short frames, as NRZ does).  D: decodable, but a frame cannot be started.
    E: not decodable (two different bits look the same on the wire)."""
    if not a["decodable"]:
        return "E"
    if not a["with_start"]:
        return "D"
    if a["max_run"] > EOF_CHIPS:
        return "C"
    return "A" if a["no_start"] else "B"


# ---------------------------------------------------------------- textbook codes
# Each is written from its definition as a waveform, then the table that produces it is
# SEARCHED for. Nothing here is copied from sdk/tessera/regs.py.

def _nrz(bits, lvl):
    return [b for b in bits]


def _nrz_inv(bits, lvl):
    return [1 - b for b in bits]


def _nrz_m(bits, lvl):                  # NRZ-Mark: a 1 is a change of level
    out = []
    for b in bits:
        lvl ^= b
        out.append(lvl)
    return out


def _nrz_s(bits, lvl):                  # NRZ-Space: a 0 is a change of level (USB)
    out = []
    for b in bits:
        lvl ^= 1 - b
        out.append(lvl)
    return out


def _rz(width, k):                      # return-to-zero: a 1 is a pulse at the start of the bit
    def f(bits, lvl):
        out = []
        for b in bits:
            out += [b] * width + [0] * (k - width)
        return out
    return f


def _manchester(bits, lvl):             # IEEE 802.3: 1 = low then high, 0 = high then low
    out = []
    for b in bits:
        out += [0, 1] if b else [1, 0]
    return out


def _manchester_thomas(bits, lvl):      # G. E. Thomas: 1 = high then low
    out = []
    for b in bits:
        out += [1, 0] if b else [0, 1]
    return out


def _diff_manchester(bits, lvl):        # change in mid bit always; a 0 also changes at the start
    out = []
    for b in bits:
        if b == 0:
            lvl ^= 1
        out.append(lvl)
        lvl ^= 1
        out.append(lvl)
    return out


def _biphase_mark(bits, lvl):           # change at every start; a 1 also changes in mid bit
    out = []
    for b in bits:
        lvl ^= 1
        out.append(lvl)
        lvl ^= b
        out.append(lvl)
    return out


def _biphase_space(bits, lvl):          # change at every start; a 0 also changes in mid bit
    out = []
    for b in bits:
        lvl ^= 1
        out.append(lvl)
        lvl ^= 1 - b
        out.append(lvl)
    return out


def _miller(bits, lvl):                 # a 1 changes in mid bit; a 0 after a 0 changes at the start
    out, prev = [], 0
    for b in bits:
        if b == 0 and prev == 0:
            lvl ^= 1
        out.append(lvl)
        lvl ^= b
        out.append(lvl)
        prev = b
    return out


def _pwm(short, long_, k):              # pulse width: 0 = short high pulse, 1 = long high pulse
    def f(bits, lvl):
        out = []
        for b in bits:
            n = long_ if b else short
            out += [1] * n + [0] * (k - n)
        return out
    return f


def _cmi(bits, lvl):                    # coded mark inversion: 0 = low,high; 1 = 00 and 11 in turn
    out, mark = [], 0
    for b in bits:
        if b:
            out += [mark, mark]
            mark ^= 1
        else:
            out += [0, 1]
    return out


NAMED = [
    # name, K, waveform, where it is used
    ("NRZ", 1, _nrz, "UART, SPI, CAN"),
    ("NRZ inverted", 1, _nrz_inv, "inverted serial lines"),
    ("NRZ-M (NRZI, 1 = change)", 1, _nrz_m, "magnetic tape, 100BASE-FX"),
    ("NRZ-S (NRZI, 0 = change)", 1, _nrz_s, "USB, HDLC"),
    ("RZ 50 %", 2, _rz(1, 2), "optical links"),
    ("Manchester (IEEE 802.3)", 2, _manchester, "10BASE-T Ethernet"),
    ("Manchester (G. E. Thomas)", 2, _manchester_thomas, "the opposite Manchester convention"),
    ("Differential Manchester", 2, _diff_manchester, "Token Ring"),
    ("Biphase-mark (FM, FM1)", 2, _biphase_mark, "S/PDIF, AES3, floppy FM"),
    ("Biphase-space (FM0)", 2, _biphase_space, "UHF RFID tag replies"),
    ("Miller (delay code, MFM)", 2, _miller, "floppy and hard disks"),
    ("Pulse width 1/3 and 2/3", 3, _pwm(1, 2, 3), "WS2812 LEDs"),
    ("Pulse width 1/4 and 3/4", 4, _pwm(1, 3, 4), "pulse-width links"),
    ("RZ 25 %", 4, _rz(1, 4), "short-pulse links"),
    ("CMI (coded mark inversion)", 2, _cmi, "E4, STM-1 electrical"),
]

ALL8 = [list(bits) for bits in itertools.product((0, 1), repeat=8)]


def find_table(k, ref):
    """Search for (toggle, table) whose waveform equals `ref` for every 8-bit message and both
    starting levels. Returns a list (empty: the code cannot be written as a table)."""
    found = []
    for toggle in (0, 1):
        table, ok = 0, True
        for p in (0, 1):
            for b in (0, 1):
                chips = None
                for x in (0, 1):
                    for lvl in (0, 1):
                        w = ref([x, p, b], lvl)
                        sym = w[2 * k:3 * k]
                        before = w[2 * k - 1]
                        c = [sym[i] ^ (sym[i - 1] if i else before) for i in range(k)] if toggle \
                            else sym
                        if chips is None:
                            chips = c
                        elif chips != c:
                            ok = False
                if ok:
                    for i, c in enumerate(chips):
                        table |= c << (4 * (p << 1 | b) + i)
        if not ok:
            continue
        if all(wave(bits, table, k, toggle, lvl) == ref(bits, lvl)
               for bits in ALL8 for lvl in (0, 1)):
            found.append((toggle, table))
    return found


# ---------------------------------------------------------------- main

def chips_str(table, k):
    e = entries(table, k)
    return ["".join(str(c) for c in e[(p, b)]) for p in (0, 1) for b in (0, 1)]


def load(path):
    with open(path) as f:
        return [line.rstrip("\n").split(",") for line in f if line.strip()]


def build(rtl_path, pred_path):
    rtl = {(int(r[0]), int(r[1]), int(r[2], 16)): r for r in load(rtl_path)}
    pred = {(int(r[0]), int(r[1]), int(r[2], 16)): r for r in load(pred_path)}
    if set(rtl) != set(pred):
        sys.exit("rtl.csv and pred.csv do not list the same codings")

    names = {}
    not_expressible = []
    for name, k, ref, used in NAMED:
        hits = find_table(k, ref)
        if not hits:
            not_expressible.append(name)
        for toggle, table in hits:
            names[(k, toggle, table)] = (name, used)

    rows, runs, disagree = [], 0, []
    counts = Counter()
    confirm = Counter()
    for key in sorted(rtl):
        k, toggle, table = key
        r, p = rtl[key], pred[key]
        masks = [int(x, 16) for x in r[3:15]]
        pmasks = [int(x, 16) for x in p[3:15]]
        runs += 12 * 9
        if masks != pmasks:
            disagree.append(key)
        best, fast, slow = int(r[15]), int(r[16], 16), int(r[17], 16)
        extra, end_err = int(r[18]), int(r[19])
        a = analyse(table, k, toggle)
        cls = classify(a)
        counts[(k, toggle, cls)] += 1

        # What the RTL showed, for the class worked out on paper.
        any_nostart = any(m == FULL for m in masks[0:4])
        any_start = any(m == FULL for m in masks[4:12])
        got = masks[best]
        tol = got != 0 and fast == got and slow == got
        if cls == "A":
            confirm["A", any_nostart] += 1
        elif cls == "B":
            confirm["B", any_start and not any_nostart] += 1
        elif cls in ("D", "E"):
            confirm[cls, not any_nostart and not any_start] += 1
        else:
            confirm["C", True] += 1

        name = names.get(key, ("", ""))[0]
        rows.append(dict(
            k=k, mode="toggle" if toggle else "level", table="%04x" % table,
            chips="/".join(chips_str(table, k)), cls=cls, name=name,
            decodable=int(a["decodable"]), uses_prev=int(a["uses_prev"]),
            max_run="inf" if a["max_run"] >= INF else a["max_run"],
            min_edges=a["min_edges"], dc_balanced=int(a["dc"]),
            dc_swing="" if a["swing"] >= INF else a["swing"],
            rtl_msgs_ok=bin(got).count("1"), idle=best & 1, align=(best >> 1) & 1,
            start=("none", "0", "1")[best >> 2], clock_5pct=int(tol),
            extra_bits_at_end="" if extra < 0 else extra, err_at_end=end_err))
    return rows, dict(runs=runs, disagree=disagree, counts=counts, confirm=confirm,
                      names=names, not_expressible=not_expressible)


def summarise(rows, info):
    total = len(rows)
    by_class = Counter(r["cls"] for r in rows)
    by_k = {}
    for k in (1, 2, 3, 4):
        sub = [r for r in rows if r["k"] == k]
        by_k[str(k)] = dict(total=len(sub), **{c: sum(1 for r in sub if r["cls"] == c)
                                               for c in "ABCDE"})
    usable = [r for r in rows if r["cls"] in "AB"]
    conf = info["confirm"]
    named = []
    for (k, toggle, table), (name, used) in sorted(info["names"].items(),
                                                   key=lambda kv: [n[0] for n in NAMED].index(kv[1][0])):
        r = next(x for x in rows if x["k"] == k and x["table"] == "%04x" % table
                 and x["mode"] == ("toggle" if toggle else "level"))
        named.append(dict(name=name, used=used, k=k, mode=r["mode"], table=r["table"],
                          chips=r["chips"], cls=r["cls"], max_run=r["max_run"],
                          dc_balanced=r["dc_balanced"], clock_5pct=r["clock_5pct"]))
    return dict(
        codings=total,
        rtl_runs=info["runs"],
        rtl_vs_prediction_disagreements=len(info["disagree"]),
        by_class={c: by_class.get(c, 0) for c in "ABCDE"},
        by_chips_per_bit=by_k,
        any_data=len(usable),
        any_data_dc_balanced=sum(1 for r in usable if r["dc_balanced"]),
        any_data_edge_every_bit=sum(1 for r in usable if r["min_edges"] >= 1),
        any_data_clock_5pct=sum(1 for r in usable if r["clock_5pct"]),
        any_data_uses_previous_bit=sum(1 for r in usable if r["uses_prev"]),
        class_confirmed_by_rtl={c: [conf.get((c, True), 0), conf.get((c, False), 0)]
                                for c in "ABCDE"},
        named=named,
        not_expressible=info["not_expressible"],
    )


FIELDS = ["k", "mode", "table", "chips", "cls", "name", "decodable", "uses_prev", "max_run",
          "min_edges", "dc_balanced", "dc_swing", "rtl_msgs_ok", "idle", "align", "start",
          "clock_5pct", "extra_bits_at_end", "err_at_end"]


def pick_unnamed(rows):
    """A few codings with no textbook name that the atlas says are good: any data, DC balanced,
    an edge in every bit, the previous bit used, clock 5 % off tolerated. Shortest runs first."""
    cand = [r for r in rows if r["cls"] == "A" and not r["name"] and r["dc_balanced"]
            and r["min_edges"] >= 1 and r["uses_prev"] and r["clock_5pct"]]
    cand.sort(key=lambda r: (r["k"] != 3, r["max_run"], r["dc_swing"], r["mode"], r["table"]))
    picks, seen_k = [], Counter()
    for r in cand:
        if seen_k[r["k"]] < 2:
            picks.append(r)
            seen_k[r["k"]] += 1
    return sorted(picks, key=lambda r: r["k"])


def report(rows, s):
    o = io.StringIO()
    w = o.write
    w("# Line Code Atlas\n\n")
    w("Tessera's line coder takes its wire format from a 16-bit table, loaded at run time. "
      "So the list of wire formats the chip can speak is not a menu in the hardware: it is every "
      "table. This page counts them, sorts them, and shows that the real Verilog handles each one "
      "as the written rules say.\n\n")
    w("Evidence level: **RTL** (the line coder and line decoder in `src/`, simulated with "
      "Verilator). Reproduce with `make -C atlas`.\n\n")
    w("## What a table is\n\n")
    w("Each data bit becomes K chips (K = 1 to 4). The chips come from a table entry chosen by "
      "{previous bit, this bit}. In level mode a chip is the line level; in toggle mode a 1 chip "
      "flips the line. That gives ")
    w("16 + 256 + 4,096 + 65,536 tables for K = 1 to 4, times 2 modes = **%s distinct codings**.\n\n"
      % format(s["codings"], ","))
    w("## Result\n\n")
    w("| | Count |\n|---|---|\n")
    w("| Distinct codings | %s |\n" % format(s["codings"], ","))
    w("| Runs through the Verilog coder and decoder (12 set-ups x 9 messages of 32 bits each) | %s |\n"
      % format(s["rtl_runs"], ","))
    w("| Runs where the Verilog and the written rules disagree | **%d** |\n"
      % s["rtl_vs_prediction_disagreements"])
    w("| Codings that carry any data and come back unchanged (classes A and B) | **%s** |\n"
      % format(s["any_data"], ","))
    w("| ... of those, DC balanced | %s |\n" % format(s["any_data_dc_balanced"], ","))
    w("| ... of those, with an edge in every bit | %s |\n" % format(s["any_data_edge_every_bit"], ","))
    w("| ... of those, that use the previous bit | %s |\n" % format(s["any_data_uses_previous_bit"], ","))
    w("| ... of those, still correct with the sender's clock 5 %% fast and 5 %% slow | %s |\n\n"
      % format(s["any_data_clock_5pct"], ","))
    w("The \"written rules\" are four sentences in `atlas/predict.c`, a separate program that "
      "shares no code with the Verilog. They predict, for every coding, set-up and message, whether "
      "the message comes back. It is a second implementation by the same authors, so it guards "
      "against slips in either one, not against a shared misunderstanding; the textbook codes "
      "below are the outside check.\n\n")
    w("## Classes\n\n")
    w("Worked out for all possible data, not only the test messages.\n\n")
    w("| Class | Meaning | K=1 | K=2 | K=3 | K=4 | All |\n|---|---|---|---|---|---|---|\n")
    meaning = {
        "A": "Any data, no start bit needed",
        "B": "Any data, after one start bit",
        "C": "Decodable, but long runs of some data have no edge (needs bit stuffing or short "
             "frames, like NRZ)",
        "D": "Decodable, but a frame cannot be started (no edge in the first two chips)",
        "E": "Not decodable: two different bits look the same on the wire",
    }
    for c in "ABCDE":
        w("| %s | %s | %s | %s |\n" % (c, meaning[c], " | ".join(
            format(s["by_chips_per_bit"][str(k)][c], ",") for k in (1, 2, 3, 4)),
            format(s["by_class"][c], ",")))
    w("\nThe RTL runs match the classes: ")
    parts = []
    for c in "ABDE":
        yes, no = s["class_confirmed_by_rtl"][c]
        parts.append("%s %s of %s" % (c, format(yes, ","), format(yes + no, ",")))
    w("; ".join(parts) + ". (Class C depends on the data, so it has no single expected result.)\n\n")
    w("## Textbook codes found in the atlas\n\n")
    w("Each code below is written in `atlas/classify.py` as a waveform, straight from its "
      "definition. The script then searches for the table that makes that waveform for every "
      "8-bit message. \"Chips\" lists the four entries {prev,bit} = 00, 01, 10, 11, first chip "
      "on the left.\n\n")
    w("| Code | Used in | K | Mode | Table | Chips | Class | Longest run | DC balanced | Clock 5 % off |\n")
    w("|---|---|---|---|---|---|---|---|---|---|\n")
    for n in s["named"]:
        w("| %s | %s | %d | %s | `0x%s` | %s | %s | %s | %s | %s |\n" % (
            n["name"], n["used"], n["k"], n["mode"], n["table"], n["chips"], n["cls"],
            n["max_run"], "yes" if n["dc_balanced"] else "no", "ok" if n["clock_5pct"] else "no"))
    w("\nNot expressible as a table (the search finds nothing): %s. " % ", ".join(s["not_expressible"]))
    w("Also out of reach by design: codes with three line levels (AMI, MLT-3), block codes "
      "(4B5B, 8b/10b), and codes whose bits have different lengths (DCC). Those are done in "
      "firmware with the timer instead.\n\n")
    w("## Codings without a textbook name\n\n")
    w("Most of the atlas is codings that are in no textbook list we know. These are the first "
      "ones it lists that carry any data, are DC balanced, have an edge in every bit, use the previous bit, "
      "and survive a clock 5 % off:\n\n")
    w("| K | Mode | Table | Chips | Longest run | DC swing |\n|---|---|---|---|---|---|\n")
    for r in pick_unnamed(rows):
        w("| %d | %s | `0x%s` | %s | %s | %s |\n" % (r["k"], r["mode"], r["table"], r["chips"],
                                                    r["max_run"], r["dc_swing"]))
    w("\n## Limits\n\n")
    w("- The coder and decoder are tested alone here, wired back to back. Pins, the crossbar and "
      "firmware are covered by the other tests.\n")
    w("- 9 messages per set-up. The classes do not rest on them: they are worked out for all "
      "data, and the 9 messages check that the Verilog follows the same rules.\n")
    w("- Clock tolerance is measured at 5 % only, on the best set-up of each coding.\n")
    w("- Bit stuffing is off in these runs. It is tested separately (USB and CAN tests).\n")
    w("- The full list is `docs/atlas/atlas.csv.gz` (one line per coding).\n")
    return o.getvalue()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rtl", default=os.path.join(HERE, "build", "rtl.csv"))
    ap.add_argument("--pred", default=os.path.join(HERE, "build", "pred.csv"))
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    rows, info = build(args.rtl, args.pred)
    s = summarise(rows, info)
    text = json.dumps(s, indent=1) + "\n"
    spath = os.path.join(OUT_DIR, "summary.json")
    if args.check:
        old = open(spath).read()
        if old != text:
            sys.exit("atlas summary changed: run `make -C atlas` and commit docs/atlas/")
        if s["rtl_vs_prediction_disagreements"]:
            sys.exit("RTL and prediction disagree")
        print("atlas check ok: %d codings, %d runs, 0 disagreements" % (s["codings"], s["rtl_runs"]))
        return
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(spath, "w") as f:
        f.write(text)
    buf = io.StringIO()
    wr = csv.DictWriter(buf, fieldnames=FIELDS, lineterminator="\n")
    wr.writeheader()
    wr.writerows(rows)
    with open(os.path.join(OUT_DIR, "atlas.csv.gz"), "wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as g:
            g.write(buf.getvalue().encode())
    with open(REPORT, "w") as f:
        f.write(report(rows, s))
    print(json.dumps({k: v for k, v in s.items() if k not in ("named",)}, indent=1))
    if info["disagree"]:
        print("DISAGREE:", info["disagree"][:20])


if __name__ == "__main__":
    main()
