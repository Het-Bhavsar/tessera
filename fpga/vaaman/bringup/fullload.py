# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""All three engines flat out at the same time, for as long as you like. Run smoke.py first; no wires needed.

    python fullload.py --port /dev/ttyACM0 --mhz 60 --minutes 30
    python fullload.py --model                                  # on the Python chip model (CI)

stress.py waits for the host most of the time; here the engines make their own data and never wait for it.
Each engine runs the same program, which fills its memory. Every 192 clocks, on every engine:

  line coder, decoder  32 bits as Manchester at 20 Mchip/s without a gap, out on a uio pin of its own and
                       back in from the same pad, compared with what was sent
  engine links         4 words to the next engine in the ring, 4 from the one before, compared
  CRC unit             4 x 32 bits; the result is mixed into the data
  data memory          loads and stores, words and bytes, on the data everything else depends on
  pins                 two more outputs per engine change with every instruction

After each block the engine compares its data with a value worked out beforehand in Python, so a fault that
hits all three engines alike is seen too. Meanwhile the host reads and writes a register without a pause. The
host only learns the counts at the end; one event line per engine shows it that blocks go by.

Pins driven: uio[2], uio[3], uio[6] and uo[1] to uo[6]. Nothing that drives them may be connected,
and no jumper may join two of them: take off 13-25 (uo[4] to uio[3]) of parts/spi.py first."""

import argparse
import os
import random
import sys
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE]

import smoke  # noqa: E402
from smoke import check, clear  # noqa: E402
from tessera import Tessera  # noqa: E402
from tessera.regs import R_SCRATCH, crc_regs, lccfg, pincfg, rxcfg, sidecfg, uio, uo  # noqa: E402

M32 = 0xFFFFFFFF
LINE, SIDE = [uio(2), uio(3), uio(6)], [uo(1), uo(3), uo(5)]
SEED, FIRST, GO = 0x1234567, 0x9E3779B9, 7
CLOCKS = 192                                    # 32 bits x 2 chips x 3 clocks
FILL = 6                                        # extra load / change / store groups per pass
NAMES = ("blocks", "line errors", "link errors", "wrong results")


def recipe():
    """What one pass does to the data x, for the program and for the Python check alike."""
    rng = random.Random(7)
    imm = lambda: (rng.choice(("add", "sub", "xor")), rng.getrandbits(16) | 1)  # noqa: E731
    return [([imm()], q) for q in range(4)], [(rng.choice(("add", "xor")), rng.randrange(8), rng.random() < 0.4)
                                                                for _ in range(FILL)]


def expected(pairs):
    """x at the end of a block of `pairs` times two passes, worked out without the chip model."""
    quarters, fill = recipe()
    x, crc, table = SEED, 0, [0] * 8
    f = {"add": lambda a, b: a + b & M32, "sub": lambda a, b: a - b & M32, "xor": lambda a, b: a ^ b}
    for _ in range(2 * pairs):
        for ops, q in quarters:
            for op, v in ops:
                x = f[op](x, v)
            x = f["xor"](x, table[q])
            table[q] = x
            crc = zlib.crc32(x.to_bytes(4, "little"), crc)
            for op, slot, byte in fill[q * FILL // 4:(q + 1) * FILL // 4]:
                x = f[op](x, table[slot] & 0xFF if byte else table[slot])
                table[slot] = x
        x ^= crc
    return x


def program(e, pairs, blocks):
    quarters, fill = recipe()
    out = []

    def one(p):
        out.append(f"""
 st [W{p}], x
 mov osr, x
 out line, 32
 in line, 32
 mov x, isr
 ld y, [W{1 - p}]
 jmp x!=y, badline{p}
okline{p}: ld x, [W{p}]""")
        for ops, q in quarters:
            out.extend(f" {op} x, {v}" for op, v in ops)
            out.append(f" ld y, [TAB + {q}]\n xor x, y\n st [TAB + {q}], x\n mov osr, x\n out crc, 32\n mov isr, x\n push block")
            wide = fill[q * FILL // 4:(q + 1) * FILL // 4]
            out.append(f" pull block\n mov y, osr\n jmp x!=y, badlink{p}{q}\noklink{p}{q}:")
            for op, slot, byte in wide:
                out.append(f" {'ldb' if byte else 'ld'} y, [{'4 * (TAB + %d)' % slot if byte else 'TAB + %d' % slot}]\n {op} x, y\n st [TAB + {slot}], x")
        out.append(" wait 1 crcidle\n mov y, crc\n xor x, y")

    out.append(f"""
block: set pindirs, 1
 set x, 0
 set y, 7
zero: st [y + TAB], x
 jmp y--, zero
 crcinit
 ld x, [PAIRS]
 st [LEFT], x
 lc on
 lc rxon
 ld x, [FIRST]
 st [W1], x
 set y, 0
 mov osr, y
 out line, 1
 mov osr, x
 out line, 32
 in line, 1
 ld x, [SEED]
again:""")
    one(0)
    one(1)
    out.append(""" ld y, [LEFT]
 sub y, 1
 st [LEFT], y
 jmp !y, last
 jmp again
last: ld y, [WANT]
 jmp x!=y, badend
okend: ld x, [BLOCKS]
 add x, 1
 st [BLOCKS], x
 mov y, x
 and y, 1
 jmp !y, even
 evt set %d
 jmp beat
even: evt clr %d
beat: ld y, [NBLOCKS]
 set t, 2000
 waitt 0
 lc rxclr
 jmp x!=y, block
 evt set %d
 wait 1 evt %d""" % (e, e, 3 + e, GO))
    out.extend(f" ld isr, [{n}]\n push block" for n in ("BLOCKS", "ELINE", "ELINK", "EEND"))
    out.append("halt: jmp halt")
    for p in (0, 1):
        out.append(f"badline{p}: ld y, [ELINE]\n add y, 1\n st [ELINE], y\n jmp okline{p}")
        for q in range(4):
            out.append(f"badlink{p}{q}: set y, oklink{p}{q}\n jmp badlink")
    out.append("badlink: mov isr, y\n ld y, [ELINK]\n add y, 1\n st [ELINK], y\n mov pc, isr")
    out.append("badend: ld y, [EEND]\n add y, 1\n st [EEND], y\n jmp okend")
    body = "\n".join(out)
    # side-set: the two extra pins change with every instruction
    lines, k = [".side_set 2"], 0
    for ln in body.replace(": ", ":\n").split("\n"):
        ln = ln.strip()
        if not ln or ln.endswith(":"):
            lines.append(ln)
            continue
        k += 1
        lines.append(f" {ln} side {1 + k % 2}")
    data = [("W0", 0), ("W1", 0), ("LEFT", 0), ("PAIRS", pairs), ("SEED", SEED), ("FIRST", FIRST),
            ("WANT", expected(pairs)), ("NBLOCKS", blocks), ("BLOCKS", 0), ("ELINE", 0), ("ELINK", 0), ("EEND", 0)]
    words = [f"{n}: .word {v}" for n, v in data]
    lines += [".org 235"] + words[:5] + ["TAB:"] + [" .word 0"] * 8 + words[5:]    # TAB on a multiple of 8
    return "\n".join(lines)


def fullload(dev, seconds, pairs, blocks=None):
    pass_time = CLOCKS / dev.clock_hz
    blocks = blocks or max(1, round(seconds / (2 * pairs * pass_time)))
    clear(dev, 0, 1, 2)
    dev.flush(0b111)
    dev.events(0)
    for e in range(3):
        dev.load(e, program(e, pairs, blocks))
        regs = crc_regs("CRC-32/ISO-HDLC")
        dev.configure(e, pin=pincfg(set_base=LINE[e], set_count=1), side=sidecfg(SIDE[e], 2), **regs,
                      lc=lccfg("manchester", LINE[e]), lcdiv=3 | rxcfg(LINE[e], eof_n=4), mask=1 << LINE[e] | 3 << SIDE[e])
    dev.link({0: 1, 1: 2, 2: 0})
    rng, traffic, wrong, beats, was = random.Random(1), 0, 0, [0] * 3, 0
    dev.start(0b111, restart_mask=0b111)
    t0 = shown = moved = time.time()
    hang = 5 + 20 * pairs * pass_time * (1000 if dev.model else 1)
    while (now := dev.events_now()) & 0b111000 != 0b111000:
        for e in range(3):
            if (now ^ was) >> e & 1:
                beats[e] += 1
                moved = time.time()
        was = now
        for _ in range(4):                      # the host link never rests either
            v = rng.getrandbits(32)
            dev.t.write(R_SCRATCH, v)
            wrong += dev.t.read(R_SCRATCH) != v
            traffic += 1
        if dev.model:
            dev.wait(2000)
        if time.time() - moved > hang:
            check("engines keep running", False, f"no engine finished a block for {hang:.0f} s; "
                  + "; ".join(str(dev.status(e)) for e in range(3)))
            dev.link({})
            return
        if time.time() - shown > 30:
            shown = time.time()
            print(f"  {(shown - t0) / 60:.1f} min: blocks seen {beats} of {blocks}, {traffic} host words, {wrong} wrong", flush=True)
    took = time.time() - t0
    dev.link({})
    dev.events(0b111000 | 1 << GO)
    words = blocks * pairs * 2
    for e in range(3):
        got = dev.drain(e, 4)
        check(f"engine {e}", got == [blocks, 0, 0, 0], ", ".join(f"{n} {v}" for n, v in zip(NAMES, got)))
    check("host link meanwhile", not wrong, f"{traffic} random words written and read back, {wrong} wrong")
    check("run", True, f"{took / 60:.1f} min; per engine {words:,} words ({words * 32:,} bits) through coder, pad and decoder, "
          f"{4 * words:,} words each way over the links, {16 * words:,} bytes through the CRC unit")
    return blocks


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--mhz", type=float, default=60.0, help="chip clock the FPGA was built for")
    ap.add_argument("--minutes", type=float, default=30)
    ap.add_argument("--report", default="fullload_report.md")
    a = ap.parse_args()
    if not (a.model or a.port):
        ap.error("give --port (hardware) or --model")
    clock_hz = int(a.mhz * 1e6)
    try:
        if a.model:
            from tessera.bench import Bench, attach_model
            dev = Tessera()
            bench = attach_model(Bench(), dev.model)
            for p in LINE:
                bench.net(f"pad{p}", [p])
            fullload(dev, 0, 20, blocks=3)
        else:
            dev = Tessera.serial(a.port, clock_hz=clock_hz, spi_hz=clock_hz // 8)
            dev.info()
            fullload(dev, a.minutes * 60, 1 << 16)
            clear(dev, 0, 1, 2)
    except Exception as e:                      # a lost link still leaves a report
        check("run", False, f"{type(e).__name__}: {e}")
    smoke.report(a.report, "All three engines at full load" + (" (chip model)" if a.model else ""))
    sys.exit(0 if all(ok for _, ok, _ in smoke.results) else 1)


if __name__ == "__main__":
    main()
