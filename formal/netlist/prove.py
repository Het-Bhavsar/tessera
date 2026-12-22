# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Proves that the netlist of the finished layout does the same as the Verilog in src/ (README.md here).

    python3 prove.py tt_um_tessera_het.v                  # the netlist from the tt_submission artifact
    python3 prove.py tt_um_tessera_het.v --sabotage 40    # and that a changed netlist is refused
    python3 prove.py --cells path/to/sg13cmos5l_stdcell_typ_1p20V_25C.lib      # write cells.json again

Needs yosys and yosys-abc. Steps:
1. Yosys turns src/ into gates and flip-flops; the netlist is read here, cell functions from cells.json.
2. Flip-flops are paired by name. Between two clocks both designs are then plain logic, from the same
   flip-flops, pins and SRAM outputs to the next flip-flop values, the pins and the SRAM inputs.
3. Synthesis merged some flip-flops. Random simulation suggests what each one equals; nothing rests on it,
   every suggestion becomes one more point to prove.
4. ABC's SAT engine shows for all values: if both designs agree now, all outputs agree and both agree after
   the next clock. The same step proves that the decoded-instruction flags stay one-hot, which the RTL promises to
   synthesis (parallel_case).
5. With rst_n low, three-valued simulation from a fully unknown state shows where both start.
"""

import argparse
import collections
import itertools
import json
import os
import random
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "..", "..", "src")
TOP = "tt_um_tessera_het"
FILES = "tt_um_tessera_het engine linecoder linedec crc_unit fifo imem sram_bb host_spi timebase sync2".split()
ONE_HOT = ("ir_oh", "ir_f3")
W = 4096                                                    # random patterns simulated at once
ONE = (1 << W) - 1
CONST = {"const0": ([], ""), "const1": ([], "1\n")}


def ident(s):
    return re.sub(r"[^A-Za-z0-9_\[\].]", "_", s)


class Design:
    """logic: net -> (input nets, rows that give 1); state: flip-flop -> next-state net; points: name -> net."""

    def __init__(self):
        self.logic, self.state, self.points = {}, {}, {}


# ---------------- the Verilog, through Yosys ----------------
def read_rtl(work):
    out = os.path.join(work, "rtl.json")
    script = f"""read_verilog {' '.join(os.path.join(SRC, f + '.v') for f in FILES)}
        hierarchy -check -top {TOP}; proc; setattr -set keep 1 w:*; flatten; opt_clean; memory_collect; memory_map
        opt_expr -keepdc; techmap; opt_expr -keepdc; dffunmap; simplemap; opt_expr -keepdc; opt_clean -purge
        write_json {out}"""
    subprocess.run(["yosys", "-q", "-p", script.replace("\n", ";")], check=True, stderr=subprocess.DEVNULL)
    m = json.load(open(out))["modules"][TOP]
    names = collections.defaultdict(set)
    for n, v in m["netnames"].items():
        for i, b in enumerate(v["bits"]):
            names[b].add(n if len(v["bits"]) == 1 else f"{n}[{i + v.get('offset', 0)}]")
    d, net, inputs = Design(), {"0": "const0", "1": "const1", "x": "undefined", "z": "undefined"}, []
    ffs = {c: v["connections"] for c, v in m["cells"].items() if v["type"] == "$_DFF_P_"}
    rams = {c: v["connections"] for c, v in m["cells"].items() if v["type"].startswith("RM_")}
    alias, onehot = {}, collections.defaultdict(list)
    for c, k in ffs.items():
        q = k["Q"][0]
        assert "clk" in names[k["C"][0]], c
        ff = net[q] = "ff:" + ident(min(names[q], key=lambda s: (len(s), s)) if names[q] else c)
        for a in names[q]:
            alias[a] = ff
            g = re.fullmatch(rf"(eng\[\d\]\.u_engine\.(?:{'|'.join(ONE_HOT)}))\[\d+\]", a)
            if g:
                onehot[g[1]].append(ff)
    for c, k in rams.items():
        for i, b in enumerate(k["A_DOUT"]):
            net[b] = f"ram:{ident(c)}.A_DOUT[{i}]"
    of = lambda b: net.get(b) or f"n{b}"                                                  # noqa: E731
    for p, v in m["ports"].items():
        for i, b in enumerate(v["bits"]):
            n = p if len(v["bits"]) == 1 else f"{p}[{i}]"
            if v["direction"] == "input":
                net[b] = n
                inputs.append(n)
    for p, v in m["ports"].items():
        if v["direction"] == "output":
            for i, b in enumerate(v["bits"]):
                d.points[p if len(v["bits"]) == 1 else f"{p}[{i}]"] = of(b)
    for c, k in rams.items():
        for p, bits in k.items():
            if p != "A_DOUT":
                d.points.update({f"ram:{ident(c)}.{p}[{i}]": of(b) for i, b in enumerate(bits)})
    rows = {"$_AND_": "11 1\n", "$_OR_": "1- 1\n-1 1\n", "$_XOR_": "10 1\n01 1\n", "$_NOT_": "0 1\n",
            "$_MUX_": "1-0 1\n-11 1\n"}
    for c, v in m["cells"].items():
        if c not in ffs and c not in rams:
            k = v["connections"]
            d.logic[of(k["Y"][0])] = ([of(k[x][0]) for x in ("A", "B", "S") if x in k], rows[v["type"]])
    d.state = {of(k["Q"][0]): of(k["D"][0]) for k in ffs.values()}
    return d, inputs, alias, list(onehot.values())


# ---------------- the netlist ----------------
def write_cells(lib):
    cells = {}
    for part in re.split(r"\n\s*cell\s*\(", open(lib).read())[1:]:
        for p in re.split(r"\n\s*pin\s*\(", part)[1:]:
            f = re.search(r'\n\s*function\s*:\s*"(.*?)"', p)
            if f:
                cells.setdefault(part[:part.index(")")].strip('" '), {})[p[:p.index(")")].strip('" ')] = f[1]
    with open(os.path.join(HERE, "cells.json"), "w") as f:
        json.dump(dict(source=os.path.basename(lib) + ", IHP Open PDK, Apache-2.0", cells=cells), f, indent=1, sort_keys=True)


def table(function):
    """Rows of the truth table of a liberty expression (! first, then ^, then * &, then + |)."""
    toks, pos = re.findall(r"\w+|[()!*&+|^]", function), 0

    def level(k):
        nonlocal pos
        if k == 3:
            t = toks[pos]
            pos += 1
            if t == "!":
                return f"(not {level(3)})"
            if t == "(":
                r = level(0)
                assert toks[pos] == ")"
                pos += 1
                return r
            return {"0": "False", "1": "True"}.get(t, t)
        r = level(k + 1)
        while pos < len(toks) and toks[pos] in ("+|", "*&", "^")[k]:
            pos += 1
            r = f"({r} {('or', 'and', '!=')[k]} {level(k + 1)})"
        return r
    code = level(0)
    assert pos == len(toks), function
    pins = sorted(set(re.findall(r"[A-Za-z_]\w*", function)))
    return pins, "".join("".join(str(int(b)) for b in v) + (" 1\n" if pins else "1\n")
                         for v in itertools.product((False, True), repeat=len(pins)) if eval(code, {}, dict(zip(pins, v))))


def parse(text):
    clean = lambda s: s.strip().lstrip("\\").strip()                                      # noqa: E731
    assert not re.search(r"\n\s*assign ", text)
    for q in re.finditer(r"\n (sg13cmos5l_\w+|RM_\w+) (\\\S+ |\S+) ?\((.*?)\);", text, re.S):
        pins = {}
        for a, b in re.findall(r"\.(\w+)\s*\((\{.*?\}|.*?)\)\s*(?:,|$)", q[3], re.S):
            pins[a] = [clean(x) for x in reversed(b.strip("{}").split(","))]
        yield q[1], clean(q[2]), pins


def read_netlist(cells, inputs, outputs, alias):
    funcs = json.load(open(os.path.join(HERE, "cells.json")))["cells"]
    tables = {}
    d, net, count = Design(), {p: p for p in inputs}, collections.Counter()
    ffs = {n: p for c, n, p in cells if "_dfr" in c}
    for n, p in ffs.items():
        q = p["Q"][0]
        q = q if q in alias or not q.endswith("[0]") else q[:-3]                         # one-bit vectors
        net[p["Q"][0]] = alias.get(q) or f"ff:netlist_only.{n}"
    assert len(set(net.values())) == len(net), "two flip-flops with one name"
    for c, n, p in cells:
        if c.startswith("RM_"):
            net.update({x: f"ram:{ident(n)}.A_DOUT[{i}]" for i, x in enumerate(p["A_DOUT"])})
    of = lambda x: net.get(x) or "w:" + ident(x)                                          # noqa: E731
    for c, n, p in cells:
        count["flip-flops" if "_dfr" in c else "SRAMs" if c.startswith("RM_") else "cells"] += 1
        if c.startswith("RM_"):
            d.points.update({f"ram:{ident(n)}.{k}[{i}]": of(x) for k, v in p.items() if k != "A_DOUT"
                             for i, x in enumerate(v)})
        elif "_dfr" not in c:
            for pin, f in funcs.get(c, {}).items():
                if p.get(pin, [""])[0]:
                    if f not in tables:
                        tables[f] = table(f)
                    d.logic[of(p[pin][0])] = ([of(p[x][0]) for x in tables[f][0]], tables[f][1])
    d.points.update({n: of(n) for n in outputs})
    d.state = {of(p["Q"][0]): of(p["D"][0]) for p in ffs.values()}
    # every flip-flop must hang on clk, not inverted, and its asynchronous reset must be tied off
    for n, p in ffs.items():
        for pin, want in (("CLK", "clk"), ("RESET_B", "const1")):
            x = of(p[pin][0])
            while x in d.logic and d.logic[x][1] == "1 1\n":
                x = d.logic[x][0][0]
            assert x == want or (want == "const1" and d.logic.get(x) == ([], "1\n")), f"{pin} of {n}: {x}"
    return d, count


# ---------------- evaluation ----------------
def walk(logic, roots, value, leaf, combine):
    for r in roots:
        st = [(r, False)]
        while st:
            x, ready = st.pop()
            if x in value:
                continue
            if x not in logic:
                value[x] = leaf(x)
            elif ready:
                value[x] = combine(*logic[x], value)
            else:
                st.append((x, True))
                st += [(y, False) for y in logic[x][0] if y not in value]
    return value


def simulate(d, roots, leaf):
    def combine(ins, rows, v):
        out = 0
        for row in rows.splitlines():
            a = ONE
            for ch, y in zip(row, ins):
                a &= v[y] if ch == "1" else ONE ^ v[y] if ch == "0" else ONE
            out |= a
        return out
    return walk(d.logic, roots, {"const0": 0, "const1": ONE, "undefined": 0}, leaf, combine)


def leaves(d, roots):
    seen = walk(d.logic, roots, {}, lambda x: True, lambda *a: False)
    return {x for x, is_leaf in seen.items() if is_leaf and x not in ("const0", "const1", "undefined")}


def after_reset(d, clocks=5):
    """Every flip-flop after some clocks with rst_n low, from an unknown state: 0, 1 or None (unknown)."""
    def combine(ins, rows, v):
        rows, known = [r.split()[0] if ins else "" for r in rows.splitlines()], set()
        for c in itertools.product(*[(0, 1) if v[y] is None else (v[y],) for y in ins]):
            known.add(any(all(ch == "-" or int(ch) == q for ch, q in zip(r, c)) for r in rows))
        return None if len(known) == 2 else int(known.pop())
    state = {}
    for _ in range(clocks):
        v = walk(d.logic, d.state.values(), {"const0": 0, "const1": 1, "undefined": None},
                 lambda x: 0 if x == "rst_n" else state.get(x), combine)
        state = {x: v[n] for x, n in d.state.items()}
    return state


# ---------------- flip-flops that exist on one side only ----------------
def explain(rtl, net, points):
    """{flip-flop: the paired flip-flop or constant it seems to equal}. Suggestions only; prove() checks them."""
    paired, rnd, pattern, same = set(rtl.state) & set(net.state), random.Random(1), {}, {}

    def leaf(x):
        x = same.get(x, x)
        if x in ("const0", "const1", "rst_n"):
            return 0 if x == "const0" else ONE
        return pattern.setdefault(x, rnd.getrandbits(W))
    todo = [(d, x) for d in (rtl, net) for x in sorted(set(d.state) - paired)]
    while True:
        now = {id(d): simulate(d, d.state.values(), leaf) for d in (rtl, net)}
        by_value = {}
        for x in sorted(paired):
            by_value.setdefault(now[id(rtl)][rtl.state[x]], x)
        by_value.update({0: "const0", ONE: "const1"})
        found = {x: by_value[now[id(d)][d.state[x]]] for d, x in todo
                 if x not in same and now[id(d)][d.state[x]] in by_value}
        if not found:
            break
        same.update(found)
    used = leaves(rtl, [rtl.points[p] for p in points]) | leaves(net, [net.points[p] for p in points])
    for d, x in todo:                       # it holds its own value: assume that it equals y, then compare
        if x in used and x not in same:
            for y in ["const0", "const1"] + sorted(paired):
                was = leaf(y)
                want = now[id(rtl)][rtl.state[y]] if y in paired else was
                if simulate(d, [d.state[x]], lambda z: was if z == x else leaf(z))[d.state[x]] == want:
                    same[x] = y
                    break
    return same


# ---------------- the proof ----------------
def prove(rtl, net, points, same, onehot, work, conflicts=900):
    """Returns (number of points, names of points that differ; empty = proven)."""
    pairs = [(p, "G", rtl.points[p], "H", net.points[p]) for p in points]
    side = {"G": rtl, "H": net}
    todo, need = [x for s, d in side.items() for x in leaves(d, [d.points[p] for p in points]) if x in same], set()
    while todo:
        x = todo.pop()
        if x not in need:
            need.add(x)
            s = "G" if x in rtl.state else "H"
            y = same[x]
            pairs.append((f"{x} = {y}", "G", rtl.state.get(y, y), s, side[s].state[x]))
            todo += [z for z in leaves(side[s], [side[s].state[x]]) if z in same]
    groups = [[same.get(x, x) for x in g] for g in onehot]
    amo = lambda k: "".join("".join("01"[i == j] for i in range(k)) + " 1\n" for j in range(-1, k))      # noqa: E731
    head = "".join(f".names {' '.join(g)} hot{k}\n{amo(len(g))}" for k, g in enumerate(groups))
    head += f".names {' '.join(f'hot{k}' for k in range(len(groups)))} OK\n{'1' * len(groups)} 1\n"

    def emit(which):
        text, inputs, done = [], set(), set()
        roots = [(p[1], p[2]) if which == 0 else (p[3], p[4]) for p in pairs]
        todo = roots + ([("G", rtl.state[x]) for g in onehot for x in g] if which == 0 else [])
        while todo:
            s, x = todo.pop()
            if (s, x) in done:
                continue
            done.add((s, x))
            ins, rows = side[s].logic.get(x) or CONST.get(x) or (None, None)
            if ins is None:
                y = same.get(x, x)                                  # the assumption about the present state
                if y in CONST:
                    ins, rows = CONST[y]
                else:
                    inputs.add(y)
                    text.append(f".names {y} {s}.{x}\n1 1\n")
                    continue
            text.append(f".names {' '.join(f'{s}.{i}' for i in ins)} {s}.{x}\n{rows}")
            todo += [(s, i) for i in ins]
        text += [f".names OK {s}.{x} o{i}\n11 1\n" for i, (s, x) in enumerate(roots)]
        if which == 0:                                              # one-hot now, so one-hot after the clock
            text += [f".names {' '.join('G.' + rtl.state[x] for x in g)} next{k}\n{amo(len(g))}" for k, g in enumerate(onehot)]
            n = len(onehot)
            text.append(f".names OK {' '.join(f'next{k}' for k in range(n))} o{len(pairs)}\n"
                        + "".join("1" + "-" * k + "0" + "-" * (n - k - 1) + " 1\n" for k in range(n)))
        else:
            text.append(f".names o{len(pairs)}\n")
        return inputs, "".join(text)
    a, b = emit(0), emit(1)
    ins = sorted(a[0] | b[0] | {x for g in groups for x in g if x not in CONST})
    head = "".join(f".names {c}\n{CONST[c][1]}" for g in groups for c in dict.fromkeys(g) if c in CONST) + head
    files = []
    for k, (_, body) in enumerate((a, b)):
        files.append(os.path.join(work, f"{'rtl' if k == 0 else 'netlist'}.blif"))
        with open(files[-1], "w") as f:
            f.write(f".model top\n.inputs {' '.join(ins)}\n.outputs {' '.join(f'o{i}' for i in range(len(pairs) + 1))}\n{head}{body}.end\n")
    out = subprocess.run(["yosys-abc", "-c", f"cec -T {conflicts} {files[0]} {files[1]}"], capture_output=True, text=True).stdout
    names = [p[0] for p in pairs] + ["the decoded flags stay one-hot"]
    if re.search(r"Networks are equivalent", out):
        return len(names), []
    bad = re.search(r"outputs:(.*)", out)
    return len(names), [names[int(i)] for i in re.findall(r"o(\d+)", bad[1])] if bad else ["no answer: " + out[-200:]]


def check(cells, rtl, inputs, alias, onehot, work, quiet=False):
    say = (lambda *a: None) if quiet else print
    outputs = [p for p in rtl.points if not p.startswith("ram:")]
    net, count = read_netlist(cells, inputs, outputs, alias)
    paired = set(rtl.state) & set(net.state)
    say(f"netlist: {dict(count)}; {len(paired)} flip-flops paired by name")
    if set(rtl.points) != set(net.points):
        return [f"pins differ: {sorted(set(rtl.points) ^ set(net.points))[:5]}"]
    ra, na = Design(), Design()
    for a, d in ((ra, rtl), (na, net)):
        a.logic, a.state = d.logic, d.state
        a.points = {**d.points, **{"next " + x: d.state[x] for x in paired}}
    points = sorted(ra.points)
    same = explain(ra, na, points) if not quiet else check.same
    check.same = same
    n, bad = prove(ra, na, points, same, onehot, work)
    say(f"{n} points compared for all states and inputs: " + ("all equal" if not bad else f"DIFFERENT at {bad}"))
    if bad:
        return bad
    r, h = after_reset(rtl), after_reset(net)
    value = lambda y: {"const0": 0, "const1": 1}.get(y, r.get(y))                         # noqa: E731
    bad = [x for x in h if h[x] is None or h[x] != value(same.get(x, x))]
    bad += [x for x in leaves(ra, [ra.points[p] for p in points]) if x in r and (r[x] is None or r[x] != value(same.get(x, x)))]
    bad += ["one-hot after reset"] * any(sum(r[x] or 0 for x in g) > 1 for g in onehot)
    say(f"after reset: {len(h)} flip-flops in the netlist, " + ("all known and as in the Verilog" if not bad else f"DIFFERENT: {bad[:5]}"))
    return bad


def sabotage(cells, rnd):
    """One change in the netlist: another gate, or two wires of one gate or of two flip-flops swapped."""
    swap = {"nand2": "nor2", "nor2": "nand2", "and2": "or2", "or2": "and2", "xor2": "xnor2", "xnor2": "xor2",
            "a21oi": "o21ai", "o21ai": "a21oi", "inv": "buf", "nand3": "nor3", "nor3": "nand3"}
    cells = list(cells)
    kind = lambda c: re.sub(r"^sg13cmos5l_|_\d+$", "", c)                                 # noqa: E731
    if rnd.random() < 0.25:
        i, j = rnd.sample([k for k, c in enumerate(cells) if "_dfr" in c[0]], 2)
        (c, n, p), (c2, n2, p2) = cells[i], cells[j]
        cells[i], cells[j] = (c, n, {**p, "D": p2["D"]}), (c2, n2, {**p2, "D": p["D"]})
        return cells, f"next values of {p['Q'][0]} and {p2['Q'][0]} swapped"
    i = rnd.choice([k for k, c in enumerate(cells) if kind(c[0]) in swap])
    c, n, p = cells[i]
    new = c.replace(kind(c), swap[kind(c)]).rsplit("_", 1)[0] + "_1"
    pins = p if kind(c) != "inv" else {"X": p["Y"], "A": p["A"]}
    if kind(c) in ("and2", "or2", "xor2", "xnor2") and set(p) != {"A", "B", "X"}:
        pins = {"A": p["A"], "B": p["B"], "X": p.get("Y") or p.get("X")}
    if kind(c) == "xor2":
        pins = {"A": p["A"], "B": p["B"], "Y": p["X"]}
    cells[i] = (new, n, pins)
    return cells, f"{n}: {kind(c)} made {swap[kind(c)]}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("netlist", nargs="?")
    ap.add_argument("--cells", metavar="LIB")
    ap.add_argument("--sabotage", type=int, default=0, metavar="N")
    a = ap.parse_args()
    if a.cells:
        write_cells(a.cells)
    if not a.netlist:
        return 0
    with tempfile.TemporaryDirectory() as work:
        rtl, inputs, alias, onehot = read_rtl(work)
        print(f"Verilog: {len(rtl.state)} flip-flops (with the unused ones)")
        cells = list(parse(open(a.netlist).read()))
        if check(cells, rtl, inputs, alias, onehot, work):
            print("NOT PROVEN")
            return 1
        print("PROVEN: the netlist does the same as the Verilog, clock for clock, from reset on")
        rnd, missed = random.Random(2026), []
        for k in range(a.sabotage):
            changed, what = sabotage(cells, rnd)
            bad = check(changed, rtl, inputs, alias, onehot, work, quiet=True)
            print(f"  {k + 1:3} {what}: " + (f"refused ({bad[0]})" if bad else "ACCEPTED"), flush=True)
            missed += [] if bad else [what]
        if a.sabotage:
            print(f"{a.sabotage - len(missed)} of {a.sabotage} changed netlists refused")
    return 0


if __name__ == "__main__":
    sys.exit(main())
