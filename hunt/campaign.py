# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""How many bugs does the chip catch? Engine 2 plays an I2C memory (emulate/i2c_eeprom.tas) with one
instruction broken, engines 0 and 1 hunt (debug/hunt_i2c.tas, i2c/host.tas). Every instruction is
taken out once, and every constant in a `set` or an ALU instruction is changed once (lowest bit).
  campaign.py OUT.md [LIMIT]     needs build/hunt (build.sh)"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "sdk"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "linux"))
from tessera import Tessera                                         # noqa: E402
from tessera.asm import assemble_file, disassemble                  # noqa: E402
from tessera.protocols import BugHunter, I2cEeprom                  # noqa: E402
from tessera.regs import R_CTRL, uio, uo                            # noqa: E402
from writes import Recorder                                         # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
NOP = assemble_file.__globals__["assemble"]("nop")[0]


def setup(path):
    rec = Recorder()
    dev = Tessera(rec)
    I2cEeprom(dev, 2, uio(0), contents=bytes(range(7, 256)))
    BugHunter(dev, uio(0), uo(1), seed=1)
    with open(path, "w") as f:
        for a, v in rec.log:
            if a != R_CTRL:                                         # hunt.cpp starts the engines
                f.write(f"{a:x} {v:x}\n")


def changes():
    out = [(0x100, 0, "nothing (a good memory)")]
    for k, w in enumerate(assemble_file("emulate/i2c_eeprom.tas", ADDR=0x50)):
        text = disassemble(w)
        if w != NOP:
            out.append((k, NOP, f"`{text}` taken out"))
        op = w >> 27
        if op == 8 or op == 9 and not w >> 17 & 1:
            out.append((k, w ^ 1, f"`{text}` became `{disassemble(w ^ 1)}`"))
    return out


def show(words):
    s = [BugHunter.step(w) for w in words if w]
    return "; ".join(f"write {x[2].hex(' ')} at {x[1]}" if x[0] == "write" else
                     f"read {x[2]} at {x[1]}" if x[0] == "read" else f"read on {x[1]}" for x in s)


def main(out, limit):
    os.makedirs(f"{HERE}/build", exist_ok=True)
    setup(f"{HERE}/build/writes.txt")
    todo = changes()
    jobs = os.cpu_count() or 1
    procs = []
    for j in range(jobs):
        p = subprocess.Popen([f"{HERE}/build/hunt", f"{HERE}/build/writes.txt", str(limit)], text=True,
                             stdin=subprocess.PIPE, stdout=open(f"{HERE}/build/out{j}.txt", "w"))
        p.stdin.write("".join(f"{w:x} {v:x}\n" for w, v, _ in todo[j::jobs]))
        p.stdin.close()
        procs.append(p)
    assert all(p.wait() == 0 for p in procs)
    res = {}
    for j in range(jobs):
        for line in open(f"{HERE}/build/out{j}.txt"):
            f = line.split()
            res[int(f[0], 16), int(f[1], 16)] = f[2:]
    rows, caught = [], 0
    for w, v, what in todo:
        r = res[w, v]
        if r[1] == "0":
            rows.append(f"| {w if w < 256 else ''} | {what} | no | | | {int(r[0]) / 60e3:.0f} | |")
            continue
        rep = [int(x, 16) for x in r[3:]]
        caught += 1
        rows.append(f"| {w if w < 256 else ''} | {what} | yes | {rep[0]} | {rep[1]} | {int(r[0]) / 60e3:.0f} | "
                    f"{show(rep[8 + 4:]) or 'the four writes that start every replay'} ({r[2]} repeats) |")
    with open(out, "w") as f:
        f.write(f"{caught} of {len(todo) - 1} changes caught.\n\n"
                "| Word | Change | Caught | Random cases | Replays | ms at 60 MHz | Shortest failing case |\n"
                "|---|---|---|---|---|---|---|\n" + "\n".join(rows) + "\n")
    print(f"{caught} of {len(todo) - 1} caught")
    return res[0x100, 0][1] == "0" and caught >= 98


if __name__ == "__main__":
    sys.exit(not main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 24_000_000))
