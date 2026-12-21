# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""FIFO limits and a long random run on the board. Run smoke.py first; no extra wires needed.

    python stress.py --port /dev/ttyACM0 --mhz 48                 # FIFO checks + 30 minutes
    python stress.py --port /dev/ttyACM0 --mhz 48 --minutes 1
    python stress.py --model --rounds 20                          # on the Python chip model (CI)

Writes stress_report.md. Checks:
  1 FIFO limits   per engine: a full TX FIFO refuses a third word; RX holds 16 words on engine 0
                  and 4 on engines 1-2; a lost non-blocking push sets the sticky dropped flag, a
                  blocking push never does; restart clears the flag; a flush empties both FIFOs
  2 stress        each round one engine, picked at random, gets a new random program (up to 256
                  words, so the whole program memory is used) while the other two keep theirs;
                  then all three transform random words, checked against the same arithmetic in
                  Python, and a random word goes through the scratch register
"""

import argparse
import random
import sys
import time

import smoke
from smoke import check, clear
from tessera import Tessera
from tessera.regs import E_TX, R_SCRATCH, ereg

M32 = 0xFFFFFFFF


def fifo_limits(dev):
    clear(dev, 0, 1, 2)
    for e in range(3):
        bit, depth = 1 << e, dev.rx_fifo_words(e)

        # TX: the engine is stopped, so nothing leaves the FIFO; raw writes skip the flow control
        dev.flush(bit)
        dev.load(e, "top: pull block\n mov isr, osr\n push block\n jmp top")
        for v in (0xA1, 0xA2, 0xA3):
            dev.t.write(ereg(e, E_TX), v)
        full = dev.status(e)["tx_count"]
        dev.start(bit)
        got = dev.drain(e, 2)
        dev.wait(1000)
        extra = dev.status(e)["rx_count"]
        check(f"engine {e} TX FIFO full", full == 2 and got == [0xA1, 0xA2] and extra == 0,
              f"{full} words held, {[hex(g) for g in got]} came out, {extra} more")

        # RX: a counter that never waits for the host, first losing words, then blocking
        for kind, lost in (("noblock", 1), ("block", 0)):
            dev.stop(bit)
            dev.flush(bit)
            dev.load(e, f"set x, 0\ntop: add x, 1\n mov isr, x\n push {kind}\n jmp top")
            dev.start(bit)
            dev.wait(2000)
            st = dev.status(e)
            got = dev.drain(e, depth)
            sticky = dev.status(e)["rx_dropped"]
            dev.start(0, restart_mask=bit)
            cleared = dev.status(e)["rx_dropped"]
            ok = (st["rx_dropped"], sticky, cleared) == (lost, lost, 0) and got == list(range(1, depth + 1))
            check(f"engine {e} RX FIFO full, push {kind}", ok,
                  f"{depth} words kept in order: {got == list(range(1, depth + 1))}; dropped flag "
                  f"{st['rx_dropped']}, after reading {sticky}, after restart {cleared}")

        # flush, with words waiting in both FIFOs
        dev.push(e, 1)
        before = dev.status(e)
        dev.flush(bit)
        after = dev.status(e)
        counts = [(s["tx_count"], s["rx_count"]) for s in (before, after)]
        check(f"engine {e} flush", min(counts[0]) > 0 and counts[1] == (0, 0),
              f"TX, RX words before {counts[0]}, after {counts[1]}")


def random_program(rng):
    """A program that turns each host word into another one, and the same function in Python."""
    ops = [(rng.choice(("add", "sub", "xor", "and", "or", "shl", "shr")), rng.getrandbits(16))
           for _ in range(rng.randint(1, 250))]
    ops = [(op, v % 8 if op in ("shl", "shr") else v | 0xFF00 if op == "and" else v) for op, v in ops]

    def transform(x):
        for op, v in ops:
            x = {"add": x + v, "sub": x - v, "xor": x ^ v, "and": x & v, "or": x | v,
                 "shl": x << v, "shr": x >> v}[op] & M32
        return x

    body = "".join(f" {op} x, {v}\n" for op, v in ops)
    return f"top: pull block\n mov x, osr\n{body} mov isr, x\n push block\n jmp top", transform


def stress(dev, seconds, rounds, seed):
    rng = random.Random(seed)
    clear(dev, 0, 1, 2)
    fn = [None] * 3
    n = words = errors = 0
    t0 = last = time.time()
    while (n < rounds) if rounds else (time.time() - t0 < seconds):
        fresh = [e for e in range(3) if fn[e] is None] or [rng.randrange(3)]
        for e in fresh:
            text, fn[e] = random_program(rng)
            keep = [k for k in range(3) if k != e and fn[k]]
            sent = {k: rng.getrandbits(32) for k in keep}
            for k in keep:                      # the others hold work across the reload
                dev.push(k, sent[k])
            dev.stop(1 << e)
            dev.load(e, text)
            dev.start(dev.enabled | 1 << e, restart_mask=1 << e, flush_mask=1 << e)
            for k in keep:
                errors += dev.drain(k, 1) != [fn[k](sent[k])]
                words += 1
        for _ in range(4):
            data = [[rng.getrandbits(32) for _ in range(rng.randint(1, 4))] for _ in range(3)]
            for e in range(3):                  # all three busy at once
                for v in data[e]:
                    dev.push(e, v)
            for e in range(3):
                errors += sum(g != fn[e](v) for g, v in zip(dev.drain(e, len(data[e])), data[e]))
                words += len(data[e])
        v = rng.getrandbits(32)
        dev.t.write(R_SCRATCH, v)
        errors += dev.t.read(R_SCRATCH) != v
        n += 1
        if time.time() - last > 30:
            last = time.time()
            print(f"  {(last - t0) / 60:.1f} min: {n} rounds, {words} words, {errors} errors", flush=True)
    check("stress", errors == 0, f"{n} rounds in {(time.time() - t0) / 60:.1f} min, one engine reprogrammed "
          f"in each; {words} words through the engines, {errors} errors (seed {seed})")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--mhz", type=float, default=60.0, help="chip clock the FPGA was built for")
    ap.add_argument("--minutes", type=float, default=30)
    ap.add_argument("--rounds", type=int, help="stop after this many rounds instead")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--report", default="stress_report.md")
    a = ap.parse_args()
    if not (a.model or a.port):
        ap.error("give --port (hardware) or --model")
    clock_hz = int(a.mhz * 1e6)
    dev = Tessera() if a.model else Tessera.serial(a.port, clock_hz=clock_hz, spi_hz=clock_hz // 8)
    try:
        fifo_limits(dev)
        stress(dev, a.minutes * 60, a.rounds, a.seed)
    except Exception as e:                      # a lost link still leaves a report
        check("run", False, f"{type(e).__name__}: {e}")
    smoke.report(a.report, "Vaaman FIFO and stress report")
    sys.exit(0 if all(ok for _, ok, _ in smoke.results) else 1)


if __name__ == "__main__":
    main()
