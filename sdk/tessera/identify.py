# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""What code is this? Find the line code of a signal nobody told us about.

Input: the times of the signal's edges (for example from `capture/edges.tas`, which stamps
every edge with the chip's clock counter). Output: every line-coder table that explains the
signal, with the bits each one reads out of it. Load the table you pick into LC_CFG and the
chip speaks and hears that code.

How: the shortest steady gap between edges gives the chip time. The signal is cut into
symbols of K chips (K = 1 to 4, level or toggle mode, first edge on chip 0 or 1). For each cut
a small search fills in the table: an unseen pattern for a {previous bit, bit} entry is tried
as a 0 and as a 1; a pattern that fits neither entry rules that branch out. At most 16 tables
survive per cut.

A signal alone cannot say which pattern means 1 and which means 0, so several tables usually
remain (Manchester and its mirror image, for example). Give `known`: the first bits you expect
(a preamble or sync word), or a function that accepts the right bit list (a CRC check).
"""

import csv
import gzip
import os


def chip_period(edges, max_div=4, tol=0.3):
    """Clocks per chip from edge times. The shortest gap is 1 chip for most codes, but 2 for
    codes such as Miller, so the gap is divided by 1, 2, ... until every gap is close to a
    whole number of chips."""
    gaps = [b - a for a, b in zip(edges, edges[1:])]
    if not gaps:
        raise ValueError("need at least two edges")
    low = [g for g in gaps if g <= 1.25 * min(gaps)]    # the cluster of shortest gaps
    shortest = sum(low) / len(low)
    off = lambda g, unit: abs(g / unit - max(1, round(g / unit)))
    for div in range(1, max_div + 1):
        start = shortest / div
        if any(off(g, start) > 0.4 for g in gaps):
            continue                                    # some gap is not a whole number of chips
        unit = start
        for _ in range(3):                              # refine with every gap
            unit = sum(gaps) / sum(max(1, round(g / unit)) for g in gaps)
        if abs(unit - start) <= 0.15 * start and all(off(g, unit) <= tol for g in gaps):
            return unit
    raise ValueError("the edges do not sit on a regular chip grid")


def chips_from_edges(edges, first_level, period=None):
    """Line level chip by chip, from the first edge to the last. `first_level` is the level
    the first edge goes to."""
    period = period or chip_period(edges)
    out, level = [], first_level
    for a, b in zip(edges, edges[1:]):
        out += [level] * max(1, round((b - a) / period))
        level ^= 1
    return out


def _solve(chips, k, toggle, before):
    """Every (table entries, bits) that explains `chips`, which start at chip 0 of a symbol.
    `before` is the line level before the first chip."""
    pats, level = [], before
    for i in range(0, len(chips) - k + 1, k):
        sym = chips[i:i + k]
        p = [sym[j] ^ (sym[j - 1] if j else level) for j in range(k)] if toggle else sym
        pats.append(sum(b << j for j, b in enumerate(p)))
        level = sym[-1]
    found = []

    def go(i, prev, ent, bits):
        while i < len(pats):
            x, e = pats[i], ent[prev]
            if x == e[0] or x == e[1]:
                b = 0 if x == e[0] else 1
                bits.append(b)
                prev, i = b, i + 1
                continue
            for b in (0, 1):                            # an entry not seen yet: try both meanings
                if e[b] is None:
                    ent2 = [list(ent[0]), list(ent[1])]
                    ent2[prev][b] = x
                    go(i + 1, b, ent2, bits + [b])
            return
        found.append((ent, bits))

    go(0, 0, [[None, None], [None, None]], [])
    return found


_ATLAS = None


def _atlas():
    """(k, mode, table) -> row of docs/atlas/atlas.csv.gz, if this is a source checkout."""
    global _ATLAS
    if _ATLAS is None:
        _ATLAS = {}
        path = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "atlas", "atlas.csv.gz")
        if os.path.exists(path):
            with gzip.open(path, "rt") as f:
                _ATLAS = {(int(r["k"]), r["mode"], int(r["table"], 16)): r for r in csv.DictReader(f)}
    return _ATLAS


def identify(edges, first_level, known=None, period=None):
    """Tables that explain a signal, best first. Each result is a dict:
    table, k, toggle, align, idle (ready for regs.lccfg / rxcfg), bits (what it reads),
    complete (every table entry was seen), name and cls (from the Line Code Atlas, if known)."""
    period = period or chip_period(edges)
    seen = chips_from_edges(edges, first_level, period)
    idle = 1 - first_level
    if callable(known):
        accept = known
    elif known is not None:
        want = list(known)
        accept = lambda bits: bits[:len(want)] == want
    else:
        accept = lambda bits: True
    out = []
    for k in (1, 2, 3, 4):
        for align in ((0,) if k == 1 else (0, 1)):
            chips = ([idle] if align else []) + seen
            for toggle in (0, 1):
                for ent, bits in _solve(chips, k, toggle, idle):
                    if not accept(bits):
                        continue
                    flat = [ent[0][0], ent[0][1], ent[1][0], ent[1][1]]
                    complete = None not in flat
                    table = sum((v or 0) << (4 * i) for i, v in enumerate(flat))
                    row = _atlas().get((k, "toggle" if toggle else "level", table), {}) if complete else {}
                    out.append(dict(table=table, k=k, toggle=toggle, align=align, idle=idle,
                                    bits=bits, complete=complete, period=period,
                                    name=row.get("name", ""), cls=row.get("cls", "")))
    out.sort(key=lambda r: (not r["complete"], not r["name"], r["k"], r["toggle"], r["table"]))
    return out


def frames_from_edges(edges, first_level, gap=12):
    """Cut a capture at the pauses (longer than `gap` times the shortest one): a list of (edges, first level)."""
    limit = gap * min(b - a for a, b in zip(edges, edges[1:]))
    out, start = [], 0
    for i in range(1, len(edges) + 1):
        if i == len(edges) or edges[i] - edges[i - 1] > limit:
            out.append((edges[start:i], first_level ^ (start & 1)))
            start = i
    return out


def identify_frames(captures, known):
    """`identify` over captures of several frames, each (edges, first level): the tables that explain every whole
    frame, best first. The first and the last frame of a capture are left out: it may start or stop inside one. A wire that is back at
    the same level after every frame points to a level code: toggle codes stop wherever the last bit leaves them.
    More chips per bit come first: one chip per bit explains any signal, so it proves little. And frames are whole
    bytes: a table shifted by one chip can read all of a frame but its last chip, which then looks like a 9th symbol.
    That shows only in some frames, so give it a few captures. The chip time comes from the frames with the finest
    steps: in a short one every gap can be an even number of chips, and alone it would look half as fast."""
    whole = [f for edges, first_level in captures for f in frames_from_edges(edges, first_level)[1:-1]]
    if not whole:
        raise ValueError("no whole frame in the captures")
    key = lambda r: (r["table"], r["k"], r["toggle"], r["align"])
    periods = [chip_period(e) for e, _ in whole]
    fine = [p for p in periods if p < 1.15 * min(periods)]
    period = sum(fine) / len(fine)
    results = [[r for r in identify(e, lv, known=known, period=period) if r["complete"]] for e, lv in whole]
    rests = len({lv for _, lv in whole}) == 1
    symbols = lambda r, e: -(-(round((e[-1] - e[0]) / r["period"]) + r["align"]) // r["k"])
    extra = lambda r: any(symbols(r, e) % 8 == 1 for e, _ in whole)
    return sorted((r for r in results[0] if all(key(r) in map(key, other) for other in results)),
                  key=lambda r: (rests and r["toggle"], extra(r), -r["k"]))


def learn_steps(frames):
    """Kinds of random step for TwinHunter from frames that were heard. `frames`: the bytes after the sync byte,
    1 to 3 each. Frames of one length that begin with the same byte are one kind. The bits that changed between
    them, and the lower bits of the same byte, become random. Returns [(fixed bits, mask)], most frequent first."""
    groups = {}
    for f in frames:
        if 1 <= len(f) <= 3:
            groups.setdefault((len(f), f[0]), []).append(f)
    out = []
    for (n, _), fs in sorted(groups.items(), key=lambda g: (-len(g[1]), g[0])):
        mask = [0] * n
        for f in fs:
            for i in range(1, n):
                mask[i] |= (1 << (f[i] ^ fs[0][i]).bit_length()) - 1
        fixed = bytes(b & ~m for b, m in zip(fs[0], mask))
        out.append((n | int.from_bytes(fixed, "little") << 8, int.from_bytes(bytes(mask), "little") << 8))
    return out
