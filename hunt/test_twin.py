# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""The chip's Verilog compares two units on its pins, or one unit and a model in engine 2, finds a step
sequence to which they answer differently and shrinks it. The judge is outside: the sequence is played on
the plain Python units, and leaving out any one step must make the difference go away.
    ../blind/build.sh && PYTHONPATH=../sdk pytest test_twin.py"""
import copy

import pytest

from units import (BAD_FRAMS, BAD_METERS, BAD_RAMS, Fram, Meter, Ram, RamAddressShort, RamLosesThird, SpiUnit, UartUnit)
from rtl import RtlTransport
from tessera import Tessera
from tessera.protocols import SpiHands, SpiRamModel, TwinHunter, UartHands
from tessera.regs import ui, uio, uo

TRIGGER, RESET = uio(0), uio(1)                      # the reset pin is the one after the trigger pin
A = dict(cs=uo(1), sck=uo(2), si=uo(3), so=ui(3))
B = dict(cs=uo(4), sck=uo(5), si=uo(6), so=ui(4))
RAM = {2: (4, 0), 3: (3, "n")}
FRAM = {**RAM, 6: (1, 0), 4: (1, 0), 5: (1, 1)}
PATTERN = [0x5A ^ 0x1D * a & 0xFF for a in range(19)]


def write(a, d):
    return 0x02 << 24 | a << 8 | d


RAM_KINDS = dict(fixed=[write(a, d) for a, d in enumerate(PATTERN)],
                 random=[(0x02 << 24, 0x0FFF), (0x03 << 24, 0x0F03)], edits=[0xFFFFFFFC, 0xFFFFF0FF, 0xFFFFFF00])
FRAM_KINDS = dict(fixed=[w for a, d in enumerate(PATTERN[:11]) for w in (6 << 24, write(a, d))] + [4 << 24],
                  random=[(6 << 24, 0), (write(0, 0), 0x07FF), (write(0, 0), 0x07FF), (4 << 24, 0), (5 << 24, 0),
                          (3 << 24, 0x0703), (3 << 24, 0x0703), (6 << 24, 0)], edits=[0xFFFFFFFC, 0xFFFFF8FF, 0xFFFFFF00])
word = UartHands.word
UART_KINDS = dict(random=[(word(b"W\0\0"), 0xFF070000), (word(b"W\0\0"), 0x1F070000), (word(b"W\0\0"), 0x1F070000)]
                  + [(word(b"R\0"), 0x070000)] * 3 + [(word(b"S"), 0), (word(b"X"), 0)],
                  edits=[0x00FFFFFF, 0xFF00FFFF], reset_us=5, recover_us=20)


def spi_pair(first, second, commands, hz=5_000_000, power=None):
    t = RtlTransport()
    dev = Tessera(t)
    ua = t.add(SpiUnit(first, *A.values(), power))
    ub = t.add(SpiUnit(second, *B.values(), power))
    return t, dev, SpiHands(**A, commands=commands, hz=hz), SpiHands(**B, commands=commands, hz=hz), ua, ub


def uart_pair(first, second, baud=1_000_000):
    t = RtlTransport()
    dev = Tessera(t)
    ua = t.add(UartUnit(first, uo(1), ui(3), RESET, 60))
    ub = t.add(UartUnit(second, uo(2), ui(4), RESET, 60, think=900))       # the two need not be equally fast
    return t, dev, UartHands(uo(1), ui(3), baud, 40), UartHands(uo(2), ui(4), baud, 40), ua, ub


def until_found(t, h, limit):
    start = t.now
    while not h.found():
        assert t.now - start < limit, "nothing found"
        t.tick(20_000)
    return t.now - start


def differs(bad, good, hands, fixed, steps, reset=False):
    """The outside judge: plays the case twice, as the chip does, and returns both answers if the second
    round differs. Without a reset units keep their contents between runs, so both start as a good unit
    is after the fixed steps, not blank."""
    show = [s if isinstance(s, tuple) else (s, None) for s in map(hands.show, fixed + steps)]
    x, y = bad(), good()
    for s in show[:len(fixed)]:
        y.answer(*s)
    x.__dict__.update(copy.deepcopy(y.__dict__))
    for _ in range(2):
        if reset:
            x, y = bad(), good()
        found = None
        for s in show:
            a, b = x.answer(*s), y.answer(*s)
            if a != b:
                found = a, b
                break
    return found


def check(t, h, bad, good, hands, limit=30_000_000, reset=False):
    clocks = until_found(t, h, limit)
    r = h.report()
    show = [hands.show(w) for w in r["steps"]]
    print(f"\n{bad.__name__}: {clocks / 60e3:.0f} ms, {r['cases']} cases, {r['runs']} runs, {show}")
    assert differs(bad, good, hands, r["fixed"], r["steps"], reset)
    for k in range(len(r["steps"])):
        assert not differs(bad, good, hands, r["fixed"], r["steps"][:k] + r["steps"][k + 1:], reset)
    n = len(t.log)                                          # now it repeats the case, with a trigger
    t.tick(clocks // r["runs"] * 6 + 200_000)
    lv = [v >> TRIGGER & 1 for _, v in t.log[n:]]
    assert sum(b > a for a, b in zip(lv, lv[1:])) >= 2
    return r


@pytest.mark.parametrize("bad", BAD_RAMS, ids=lambda c: c.__name__)
def test_ram_against_a_good_one(bad):
    t, dev, a, b, *_ = spi_pair(bad(), Ram(), RAM)
    check(t, TwinHunter(dev, a, b, trigger=TRIGGER, **RAM_KINDS), bad, Ram, a)


@pytest.mark.parametrize("bad", BAD_RAMS, ids=lambda c: c.__name__)
def test_ram_against_the_model(bad):
    t = RtlTransport()
    dev = Tessera(t)
    t.add(SpiUnit(bad(), *A.values()))
    a = SpiHands(**A, commands=RAM)
    check(t, TwinHunter(dev, a, SpiRamModel(), trigger=TRIGGER, **RAM_KINDS), bad, Ram, a)


@pytest.mark.parametrize("bad", BAD_FRAMS, ids=lambda c: c.__name__)
def test_fram_against_a_good_one(bad):
    t, dev, a, b, *_ = spi_pair(bad(), Fram(), FRAM)
    check(t, TwinHunter(dev, a, b, trigger=TRIGGER, **FRAM_KINDS), bad, Fram, a)


@pytest.mark.parametrize("bad", BAD_METERS, ids=lambda c: c.__name__)
def test_uart_device_against_a_good_one(bad):
    t, dev, a, b, *_ = uart_pair(bad(), Meter())
    check(t, TwinHunter(dev, a, b, trigger=TRIGGER, **UART_KINDS), bad, Meter, a, limit=60_000_000, reset=True)


def test_two_good_units_raise_no_alarm():
    for pair, unit, kinds, args in ((spi_pair, Ram, RAM_KINDS, (RAM,)), (spi_pair, Fram, FRAM_KINDS, (FRAM,)),
                                    (uart_pair, Meter, UART_KINDS, ())):
        t, dev, a, b, ua, ub = pair(unit(), unit(), *args)
        h = TwinHunter(dev, a, b, trigger=TRIGGER, **kinds)
        t.tick(6_000_000)
        assert not h.found() and ua.steps > 300 and abs(ua.steps - ub.steps) <= 1


def test_switching_the_supply_makes_a_counting_fault_repeat():
    """This fault depends on a count that goes on from run to run. With this seed and no reset the case
    fails only every second time, and the chip keeps 3 steps too many (README.md, limits)."""
    t, dev, a, b, *_ = spi_pair(RamLosesThird(), Ram(), RAM, power=RESET)
    h = TwinHunter(dev, a, b, trigger=TRIGGER, seed=9 * 7919, reset_us=20, recover_us=20, **RAM_KINDS)
    check(t, h, RamLosesThird, Ram, a, reset=True)


def test_which_one_is_faulty_does_not_matter():
    t, dev, a, b, *_ = spi_pair(Ram(), RamAddressShort(), RAM)
    r = check(t, TwinHunter(dev, a, b, trigger=TRIGGER, **RAM_KINDS), RamAddressShort, Ram, a)
    assert r["unit"] != r["opinion"]


def test_reset_pin():
    t, dev, a, b, *_ = spi_pair(Ram(), Ram(), RAM)
    TwinHunter(dev, a, b, trigger=TRIGGER, reset_us=20, recover_us=50, **RAM_KINDS)
    t.tick(1000)
    n = len(t.log)
    t.tick(400_000)
    e = [(x, v >> RESET & 1) for x, v in t.log[n:]]
    e = [(x, v) for (x, v), (_, p) in zip(e[1:], e) if v != p]
    high = [b - a for (a, v), (b, _) in zip(e, e[1:]) if v]
    assert high and all(abs(w - 1200) <= 2 for w in high)
