# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""A blind test: somebody makes up a line code, a device and a bug; the chip has to find all three (README.md).

    python3 blind.py seal secret.py         # its fingerprint, to be published before the run
    python3 blind.py run secret.py          # the test, on the chip's Verilog; writes blind_report.md

`solve` is all that works on the problem. It gets the pins and the sync byte and nothing else from the file.
`judge` opens the file afterwards."""
import argparse
import copy
import hashlib
import importlib.util
import itertools
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, ".."), os.path.join(HERE, "..", "..", "sdk")]

import units  # noqa: E402,F401  (puts blind/ on the path)
from rtl import RtlTransport  # noqa: E402
from units import Controller, LineUnit  # noqa: E402
from tessera import Tessera  # noqa: E402
from tessera.identify import identify_frames, learn_steps  # noqa: E402
from tessera.protocols import EdgeBurst, LineHands, LineListener, TwinHunter, ask  # noqa: E402
from tessera.regs import ui, uio, uo  # noqa: E402

LISTEN, TX, RX = ui(5), (uo(1), uo(2)), (ui(3), ui(4))
TRIGGER, RESET = uio(0), uio(1)


def solve(dev, sync, clocks, say=print, quiet_us=None, reset_us=5, recover_us=20):
    """Everything the chip and its software find out. `clocks()` lets time pass. The times are for real parts: how long
    to wait for an answer, and how long the reset pulse and the pause after it are."""
    captures = []
    for _ in range(12):
        cap = EdgeBurst(dev, 0, LISTEN)
        captures.append((cap.read(), cap.first_level))
    codes = identify_frames(captures, [sync >> i & 1 for i in range(8)])
    if not codes:
        say("no line code explains the signal")
        return {}
    code = codes[0]
    text = {f"{p}{b}": "".join(str(code["table"] >> (8 * p + 4 * b + i) & 1) for i in range(code["k"]))
            for p in (0, 1) for b in (0, 1)}
    say(f"line code: {code['period']:.1f} clocks per chip, {code['k']} chips per bit, "
        f"{'changes' if code['toggle'] else 'levels'} {text}")
    ear, heard = LineListener(dev, 0, LISTEN, code), []
    for _ in range(80):
        bits = ear.read()
        data = bytes(sum(b << j for j, b in enumerate(bits[i:i + 8])) for i in range(0, len(bits) - 7, 8))
        if data[:1] == bytes([sync]):
            heard.append(data[1:])
        if len(heard) == 60:
            break
    kinds = learn_steps(heard)[:8]
    if not kinds:
        say("the line code does not read the frames")
        return dict(code=code)
    for f, m in kinds:
        say(f"command: {LineHands.show(f)}, random bits {LineHands.show(m | f & 3)}")
    quiet = quiet_us or max(80, 20 * code["period"] * code["k"] / 60 + 60)
    hands = [LineHands(TX[k], RX[k], code, sync, quiet_us=quiet) for k in (0, 1)]
    out = dict(code=code, heard=heard, kinds=kinds, hands=hands[0])
    for k in (0, 1):
        got = [LineHands.answer(w) for w in ask(dev, 0, hands[k], [f for f, _ in kinds])]
        say(f"device {'AB'[k]} answers {got}")
        if not any(got):
            say("a device that never answers cannot be compared")
            return out
    h = TwinHunter(dev, *hands, random=kinds, edits=[0x00FFFFFF, 0xFF00FFFF], trigger=TRIGGER, reset_us=reset_us, recover_us=recover_us)
    while not h.found():
        if not clocks():
            say("no difference between the two devices found in the time given")
            return out
    out["report"] = r = h.report()
    say(f"difference after {r['cases']} random cases, cut down to: {[LineHands.show(s) for s in r['steps']]}; A answers "
        f"{LineHands.answer(r['unit'])}, B {LineHands.answer(r['opinion'])}")
    return out


def judge(s, found):
    """[(question, right?, detail)], with the secret open."""
    want = sum(int(c) << (8 * p + 4 * b + i) for (p, b), v in s.CODE.items() for i, c in enumerate(v))
    code, r = found.get("code"), found.get("report")
    rows = [("the line code", bool(code) and not code["toggle"] and (code["table"], code["k"]) == (want, len(s.CODE[0, 0])), str(s.CODE)),
            ("the speed", bool(code) and abs(code["period"] - s.CHIP) < 0.05 * s.CHIP, f"{s.CHIP} clocks per chip"),
            ("every frame it heard was sent", bool(found.get("heard")) and set(found["heard"]) <= set(s.TRAFFIC), ""),
            ("every kind of command heard", {(len(c), c[0]) for c in s.TRAFFIC} == {(len(c), c[0]) for c in found.get("heard", [])}, "")]

    def differ(steps):
        a, b = s.Bad(), s.Good()
        return any(a.answer(c) != b.answer(c) for c in steps)
    steps = [LineHands.show(x) for x in r["steps"]] if r else []
    rows += [("the case shows the bug", bool(steps) and differ(steps), f"{(s.Bad.__doc__ or '').strip()}"),
             ("no step of it can be left out", bool(steps) and not any(differ(steps[:k] + steps[k + 1:]) for k in range(len(steps))), "")]
    return rows


def limits(s):
    """What the chip does not claim to handle (README.md). The test runs anyway."""
    c, out = s.CODE, []
    if len({len(v) for v in c.values()}) != 1 or not 2 <= len(c[0, 0]) <= 4 or c[0, 0] == c[0, 1] or c[1, 0] == c[1, 1]:
        out.append("CODE needs 2 to 4 chips everywhere, and two different patterns after each bit")
    if "1" not in c[0, s.SYNC & 1][:2]:
        out.append("the first edge of a frame comes later than the second chip")
    runs = ["".join(c[p, b] for p, b in zip((0,) + v, v)) for v in itertools.product((0, 1), repeat=9)]
    if any("0" * 7 in x or "1" * 7 in x for x in runs):
        out.append("some message keeps the wire quiet for 7 chips")
    if len({s.SYNC >> i & 3 for i in range(7)}) < 4:
        out.append("the sync byte does not contain 00, 01, 10 and 11, so it cannot show the whole code")
    if not any(x[-1] >> 7 for x in s.TRAFFIC if x):
        out.append("no command ends in a byte of 0x80 or more, so the last chip of a frame may never be seen")
    if not all(1 <= len(x) <= 3 for x in s.TRAFFIC):
        out.append("commands must have 1 to 3 bytes")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=("seal", "run"))
    ap.add_argument("secret")
    ap.add_argument("--seconds", type=float, default=5, help="chip time for the hunt")
    ap.add_argument("--same", action="store_true", help="two good devices: nothing may be found")
    ap.add_argument("--report", default="blind_report.md")
    a = ap.parse_args()
    seal = hashlib.sha256(open(a.secret, "rb").read()).hexdigest()
    print("sha256", seal)
    if a.what == "seal":
        return 0
    spec = importlib.util.spec_from_file_location("secret", a.secret)
    s = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(s)
    out = limits(s)
    for x in out:
        print("outside the limits we state:", x)
    t = RtlTransport()
    dev = Tessera(t)
    t.add(Controller(copy.copy(s.TRAFFIC), LISTEN, s.CODE, s.CHIP, s.SYNC, pause=60 * s.CHIP))
    for k, cls in enumerate((s.Good if a.same else s.Bad, s.Good)):
        t.add(LineUnit(cls(), TX[k], RX[k], RESET, s.CODE, s.CHIP, s.SYNC, think=2000 + 900 * k))
    end = []

    def clocks():
        end[:] = end or [t.now + a.seconds * dev.clock_hz]
        t.tick(50_000)
        return t.now < end[0]
    lines = []

    def say(x):
        print(" ", x, flush=True)
        lines.append(x)
    found = solve(dev, s.SYNC, clocks, say)
    rows = judge(s, found)
    if a.same:
        rows = rows[:4] + [("two good devices, no alarm", "hands" in found and "report" not in found, "")]
    print()
    for q, good, detail in rows:
        print(f"[{'PASS' if good else 'FAIL'}] {q}" + (f" ({detail})" if detail else ""))
    with open(a.report, "w") as f:
        f.write(f"# Blind test\n\nSecret file: sha256 `{seal}`. Run on the chip's Verilog at 60 MHz.\n\n"
                + "".join(f"Outside the limits we state: {x}.\n\n" for x in out)
                + "What the chip and its software reported:\n\n" + "".join(f"- {x}\n" for x in lines)
                + "\n| Compared with the secret | Result | |\n|---|---|---|\n"
                + "".join(f"| {q} | {'pass' if good else 'FAIL'} | {detail} |\n" for q, good, detail in rows))
    return 0 if all(r[1] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
