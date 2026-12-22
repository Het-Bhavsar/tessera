# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""A wire nobody described: find out how it codes bits, hear the commands, speak it, find the bug.

The chip (its Verilog) listens to a working system, then drives a good and a faulty device. It is told the
sync byte and that both wires idle low; not the coding, the speed or the commands. The devices and their
coder and decoder are in units.py. As in test_twin.py, the reported steps are replayed on plain Python devices."""
import itertools
import random

import pytest

import units
from rtl import RtlTransport
from tessera import Tessera
from tessera.identify import identify_frames, learn_steps
from tessera.protocols import EdgeBurst, LineHands, LineListener, TwinHunter, ask
from tessera.regs import ui, uio, uo
from test_twin import RESET, TRIGGER, check
from units import BAD_METERS, Controller, LineUnit, Meter

SYNC = 0x4D                                         # 1 0 1 1 0 0 1 0, first bit first
SYNC_BITS = [SYNC >> i & 1 for i in range(8)]
CODES = {"no_name": (units.NO_NAME, 30), "three": (units.THREE, 47), "manchester": (units.MANCHESTER, 64)}


def traffic(n=60, seed=5):
    r = random.Random(seed)
    make = [lambda: bytes([0x57, r.randrange(8), r.randrange(256)]), lambda: bytes([0x52, r.randrange(8)]),
            lambda: b"S", lambda: b"V"]
    return [make[r.choice((0, 0, 1, 1, 2, 3))]() for _ in range(n)]


def find_code(dev, pin):
    """The codings that explain the wire at `pin`, from the edges of a few frames. Only the sync byte is known."""
    captures = []
    for _ in range(12):
        cap = EdgeBurst(dev, 0, pin)
        captures.append((cap.read(), cap.first_level))
    return identify_frames(captures, SYNC_BITS)


def hear(dev, pin, code, frames=40):
    """The commands on the wire, as bytes after the sync byte."""
    heard, ear = [], LineListener(dev, 0, pin, code)
    while len(heard) < frames:
        bits = ear.read()
        data = bytes(sum(b << j for j, b in enumerate(bits[i:i + 8])) for i in range(0, len(bits) - 7, 8))
        if data[:1] == bytes([SYNC]):
            heard.append(data[1:])
    return heard


def system(code, chip, first, second):
    t = RtlTransport()
    dev = Tessera(t)
    t.add(Controller(traffic(), ui(5), code, chip, SYNC, pause=60 * chip))
    units_ = [t.add(LineUnit(u, uo(k + 1), ui(3 + k), RESET, code, chip, SYNC, think=2000 + 900 * k))
              for k, u in enumerate((first, second))]
    return t, dev, units_


def attack(dev, code, steps, chip):
    hands = [LineHands(uo(k + 1), ui(3 + k), code, SYNC, quiet_us=80) for k in (0, 1)]
    return hands[0], TwinHunter(dev, *hands, random=steps, edits=[0x00FFFFFF, 0xFF00FFFF], trigger=TRIGGER,
                                reset_us=5, recover_us=20)


@pytest.mark.parametrize("name", CODES)
@pytest.mark.parametrize("bad", BAD_METERS, ids=lambda c: c.__name__)
def test_from_an_unknown_wire_to_the_bug(name, bad):
    code, chip = CODES[name]
    t, dev, _ = system(code, chip, bad(), Meter())
    found = find_code(dev, ui(5))
    c = found[0]
    want = {(p, b): sum(int(x) << i for i, x in enumerate(s)) for (p, b), s in code.items()}
    assert abs(c["period"] - chip) < 0.05 * chip
    assert any((r["k"], r["toggle"]) == (len(code[0, 0]), 0)
               and all(r["table"] >> (8 * p + 4 * b) & 15 == v for (p, b), v in want.items()) for r in found)
    heard = hear(dev, ui(5), c)
    sent = traffic()
    assert any(heard == [sent[(i + k) % len(sent)] for k in range(len(heard))] for i in range(len(sent)))
    steps = learn_steps(heard)
    print(f"\n{name}: {len(found)} table(s), {c['period']:.1f} clocks per chip, commands",
          [(LineHands.show(f), hex(m)) for f, m in steps], f"after {t.now / 60e3:.1f} ms")
    assert len(steps) == 4
    good = LineHands(uo(2), ui(4), c, SYNC, quiet_us=80)                              # now speak: does it answer?
    said = [LineHands.word(b) for b in (b"W\x03\xda", b"R\x03", b"S", b"V")]
    assert [LineHands.answer(w) for w in ask(dev, 0, good, said)] == [b"K", b"\xda", b"\x01\x00", b"E"]
    hands, h = attack(dev, c, steps, chip)
    check(t, h, bad, Meter, hands, limit=200_000_000, reset=True)


@pytest.mark.parametrize("name", CODES)
def test_two_good_devices_raise_no_alarm(name):
    code, chip = CODES[name]
    t, dev, (a, b) = system(code, chip, Meter(), Meter())
    c = find_code(dev, ui(5))[0]
    _, h = attack(dev, c, learn_steps(hear(dev, ui(5), c)), chip)
    t.tick(20_000_000)
    assert not h.found() and a.steps > 300 and abs(a.steps - b.steps) <= 1


def invent(r):
    """A random level code of 2 to 4 chips per bit that the chip's receiver can start on: a bit can be told from
    the other, the first edge is in the first two chips, and no message keeps the wire quiet for 7 chips."""
    while True:
        k = r.choice((2, 3, 4))
        code = {(p, b): "".join(r.choice("01") for _ in range(k)) for p in (0, 1) for b in (0, 1)}
        if code[0, 0] == code[0, 1] or code[1, 0] == code[1, 1] or "1" not in code[0, 1][:2]:
            continue
        runs = ("".join(code[p, b] for p, b in zip((0,) + bits, bits)) for bits in itertools.product((0, 1), repeat=9))
        if not any("0" * 7 in s or "1" * 7 in s for s in runs):
            return code


@pytest.mark.parametrize("seed", range(3, 7))
def test_invented_codes(seed):
    """Ten codes nobody chose: find each one, hear twelve commands, then ask the device four things."""
    r = random.Random(seed)
    for _ in range(10):
        code, chip = invent(r), r.randrange(24, 90)
        t, dev, _ = system(code, chip, Meter(), Meter())
        c = find_code(dev, ui(5))[0]
        heard, sent = hear(dev, ui(5), c, 12), traffic()
        assert any(heard == [sent[(i + k) % len(sent)] for k in range(12)] for i in range(len(sent))), code
        hands = LineHands(uo(2), ui(4), c, SYNC, quiet_us=80 + chip / 2)
        said = [LineHands.word(b) for b in (b"W\x03\xda", b"R\x03", b"S", b"V")]
        assert [LineHands.answer(w) for w in ask(dev, 0, hands, said)] == [b"K", b"\xda", b"\x01\x00", b"E"], code
