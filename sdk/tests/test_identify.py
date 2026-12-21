# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""tessera.identify: name the line code of a signal from its edge times alone.

The signals are made by the reference encoders in tessera.decode (written from the codes'
definitions), stretched to a chip time the identifier is not told, with jitter on every edge."""

import random

import pytest

from tessera.decode import ref_line
from tessera.identify import chip_period, identify
from tessera.regs import LINE_CODES

PREAMBLE = [1, 0, 1, 0, 1, 0, 1, 1, 0, 0, 1, 0]


def edges_of(levels, period, idle, jitter, rng):
    out, prev = [], idle
    for i, v in enumerate(levels):
        if v != prev:
            out.append(round(1000 + i * period + rng.uniform(-jitter, jitter)))
        prev = v
    return out


@pytest.mark.parametrize("code", ["nrzi", "manchester", "diffman", "bmc", "miller"])
@pytest.mark.parametrize("period", [7, 20, 133.3])
def test_names_the_code_and_reads_the_bits(code, period):
    rng = random.Random(len(code) * 1000 + int(period))
    # NRZI shows nothing until its first 0 (a 1 is "no change"), so its frame starts with a 0
    start = [0] if code == "nrzi" else []
    bits = start + PREAMBLE + [rng.randint(0, 1) for _ in range(120)]
    idle = 0
    levels = ref_line(bits, code, start_level=idle)
    per_bit = LINE_CODES[code][1]
    edges = edges_of(levels, period, idle, jitter=period * 0.04, rng=rng)
    first_level = 1 - idle
    assert abs(chip_period(edges) - period) / period < 0.01
    got = identify(edges, first_level, known=start + PREAMBLE)
    assert got, "nothing explains the signal"
    best = got[0]
    assert (best["table"], best["k"], best["toggle"]) == LINE_CODES[code]
    n = len(best["bits"])
    assert n >= len(bits) - 4 and best["bits"] == bits[:n]
    assert best["complete"] and best["name"] and best["k"] == per_bit


def test_without_a_known_start_the_mirror_image_stays():
    rng = random.Random(7)
    bits = [rng.randint(0, 1) for _ in range(100)]
    edges = edges_of(ref_line([1] + bits, "manchester"), 10, 0, 0, rng)
    names = {r["name"] for r in identify(edges, 1) if r["complete"] and r["k"] == 2}
    assert "Manchester (IEEE 802.3)" in names and "Manchester (G. E. Thomas)" in names


def test_a_check_function_picks_the_table():
    rng = random.Random(9)
    bits = [1] + [rng.randint(0, 1) for _ in range(63)]
    edges = edges_of(ref_line(bits + [1, 0], "bmc"), 16, 0, 1, rng)
    parity = sum(bits) & 1
    ok = lambda b: len(b) >= 64 and b[0] == 1 and sum(b[:64]) & 1 == parity and b[:8] == bits[:8]
    got = identify(edges, 1, known=ok)
    assert got and got[0]["name"] == "Biphase-mark (FM, FM1)"


def test_irregular_edges_are_refused():
    with pytest.raises(ValueError):
        chip_period([0, 10, 23, 31, 47, 52, 66, 71])


# ---- the whole loop on the chip model: capture, name the code, load its table, receive

def test_capture_identify_then_receive_on_the_chip_model():
    from tessera import Tessera
    from tessera.protocols import EdgeCapture, LineRx, LineTx
    from tessera.regs import ui, uo
    from tessera.sim import wire

    secret = LINE_CODES["fm0"]                      # the identifier is never given this
    chip = 400
    pre = [1, 0, 1, 1, 0, 0, 1, 0]
    rng = random.Random(3)
    bits = pre + [rng.randint(0, 1) for _ in range(56)]
    words = [sum(b << i for i, b in enumerate(bits[w * 32:w * 32 + 32])) for w in range(2)]

    dev = Tessera()
    wire(dev.model, uo(3), 4)
    cap = EdgeCapture(dev, 0, ui(4), idle=0)
    LineTx(dev, 1, uo(3), code=secret, chip_clocks=chip).send(words)
    edges = cap.read()
    best = identify(edges, cap.first_level, known=pre)[0]
    assert (best["table"], best["k"], best["toggle"]) == secret
    assert best["name"] == "Biphase-space (FM0)" and abs(best["period"] - chip) < 1
    assert best["bits"] == bits[:len(best["bits"])] and len(best["bits"]) >= 62

    # now use what was learned: a receiver with the found table reads the next frame
    found = (best["table"], best["k"], best["toggle"])
    rx = LineRx(dev, 0, ui(4), code=found, chip_clocks=round(best["period"]),
                align=best["align"], eof_n=6)
    second = [0x600DF00D, 0x12345678]
    LineTx(dev, 1, uo(3), code=secret, chip_clocks=chip).send(second)
    assert rx.receive(2) == second
