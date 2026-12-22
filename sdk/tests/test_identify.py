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


def test_frames_and_commands_from_a_capture():
    """A capture that starts and stops inside a frame: the whole frames give one table, and their bytes the commands."""
    from tessera.identify import frames_from_edges, learn_steps
    a, b = [10, 20, 40, 50], [1000, 1010, 1030, 1050, 1060]
    assert frames_from_edges(a + b + [3000, 3010], 1) == [(a, 1), (b, 1), ([3000, 3010], 0)]
    heard = [b"W\x02\x80", b"S", b"W\x05\x01", b"R\x03", b"R\x01", b"W\x02\x44", b"", b"long one"]
    assert learn_steps(heard) == [(3 | 0x57 << 8, 0xFF07 << 16), (2 | 0x52 << 8, 0x03 << 16), (1 | 0x53 << 8, 0)]


def test_answer_of_the_line_hands():
    from tessera.protocols import LineHands
    bits = lambda data, extra=0: (8 * len(data) + extra) << 24 | (int.from_bytes(data, "little") << (32 - 8 * len(data) - extra) >> 8)
    assert LineHands.answer(bits(b"MK")) == b"K" and LineHands.answer(bits(b"MK", 2)) == b"K"
    assert LineHands.answer(bits(b"M\x07\x30", 1)) == b"\x07\x30" and LineHands.answer(bits(b"M")) == b""
    assert LineHands.answer(0) == b"" and LineHands.answer(40 << 24) is None


def test_frames_of_one_wire_share_one_speed():
    """Three chips per bit; in one frame every gap is an even number of chips. And the last chip of a frame that ends in
    a 1 tells the right table from one that is shifted by a chip."""
    from tessera.identify import identify_frames
    code = {(0, 0): "110", (0, 1): "011", (1, 0): "000", (1, 1): "110"}

    def capture(frames, chip=64):
        edges, level, t = [], 0, 1000
        for f in frames:
            prev = 0
            for byte in f:
                for i in range(8):
                    for c in code[prev, byte >> i & 1]:
                        if int(c) != level:
                            edges.append(t)
                            level ^= 1
                        t += chip
                    prev = byte >> i & 1
            if level:
                edges.append(t)
                level = 0
            t += 60 * chip
        return edges, 1
    known = [0x4D >> i & 1 for i in range(8)]
    frames = [b"M", b"MV", b"MR\x05", b"MW\x02\xe3", b"MV", b"M"]
    best = identify_frames([capture(frames)], known)[0]
    want = sum(int(c) << (8 * p + 4 * b + i) for (p, b), v in code.items() for i, c in enumerate(v))
    assert (best["table"], best["k"], best["toggle"]) == (want, 3, 0) and abs(best["period"] - 64) < 0.1
