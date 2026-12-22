# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""The chip finds and shrinks a bug in an I2C memory on its own (debug/hunt_i2c.tas).

The judge is outside the firmware: devices.MemoryPart replays the reported steps on a good and on
a faulty part, and every way to leave one step out is tried."""

import pytest

from tessera import Tessera
from tessera.bench import Bench, attach_model
from tessera.devices import BUGGY_PARTS, I2cPart, MemoryPart
from tessera.protocols import BugHunter
from tessera.regs import uio, uo

FAST = 2_500_000                # SCL for simulation only: 24 clocks per bit


def hunter(part, seed=1, busy=0, steps=12, **kw):
    dev = Tessera()
    b = attach_model(Bench(), dev.model)
    b.net("sda", uio(0))
    b.net("scl", uio(1))
    b.net("trig", uo(1), push_pull=True)
    wire = b.add(I2cPart("sda", "scl", 0x50, part, busy=busy))
    return dev, b, wire, BugHunter(dev, uio(0), uo(1), seed=seed, steps=steps, hz=FAST, **kw)


def until_found(dev, h, limit):
    for k in range(limit // 5000):
        dev.model.tick(5000)
        if h.found():
            return (k + 1) * 5000
    raise AssertionError("nothing found")


def wrong(cls, steps, page=256):
    """(right, wrong) for each wrong byte when the steps are played over and over, as the chip does:
    second round, only addresses 0-15 count, a round ends with the first step that reads wrong."""
    good, bad = MemoryPart(page), cls(page)
    for _ in range(2):
        for s in steps:
            pairs = zip(good.replay([s]), bad.replay([s]))
            found = [(g, f) for (a, g), (_, f) in pairs if a < 16 and g != f]
            if found:
                break
    return found


@pytest.mark.parametrize("cls", BUGGY_PARTS, ids=lambda c: c.__name__)
def test_finds_and_shrinks(cls):
    dev, b, wire, h = hunter(cls())
    until_found(dev, h, 6_000_000)
    r = h.report()
    case = r["reset"] + r["steps"]
    assert len(r["reset"]) == 4 and r["steps"]
    assert (r["want"], r["got"]) == wrong(cls, case)[-1]
    for k in range(len(r["steps"])):                    # no step can be left out
        assert not wrong(cls, r["reset"] + r["steps"][:k] + r["steps"][k + 1:])
    n = len(b.trace["trig"])                            # it now repeats the short case
    dev.model.tick(60_000)
    t = b.trace["trig"][n:]
    assert sum(1 for p, q in zip(t, t[1:]) if q > p) >= 2


@pytest.mark.parametrize("page,busy,poll", [(256, 0, 0), (8, 0, 0), (16, 3000, 60)])
def test_a_good_memory_raises_no_alarm(page, busy, poll):
    dev, b, wire, h = hunter(MemoryPart(page), page=page, busy=busy, poll=poll)
    dev.model.tick(200_000)
    assert not h.found() and max(b.trace["trig"][100:]) == 0
    assert wire.starts > 50 and (wire.refused > 50) == bool(busy)


def test_a_memory_that_stops_answering_is_a_bug():
    dev, b, wire, h = hunter(MemoryPart(), poll=3)
    dev.model.tick(50_000)
    wire.addr = 0x51
    until_found(dev, h, 2_000_000)
    r = h.report()
    assert r["got"] is None
