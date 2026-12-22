# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""The chip hunts for a bug in an I2C memory and shrinks it, alone (debug/hunt_i2c.tas).

    python hunt.py --port /dev/ttyACM0 --mhz 60             # no parts: engine 2 plays the memory
    python hunt.py --port /dev/ttyACM0 --mhz 60 --eeprom    # a real 24C02 at address 0x50
    python hunt.py --model                                  # chip model (CI)

Run on the board on 22 Dec 2026 in the first form; --eeprom not yet. Needs a bitstream with ISA v1 (VERSION 6).

Wires (Vaaman outer header): none for the first form, only 4.7 kohm pull-ups to 3.3 V on pin 31 (uio[0],
SDA) and pin 35 (uio[1], SCL). For --eeprom: the 24C02's SDA and SCL on the same two pins, its VCC on
3.3 V, GND, A0-A2 and WP on GND. ITS BYTES 0-15 ARE OVERWRITTEN, and each replay writes them again: a
24C02 is rated for a limited number of writes, so do not leave it running for hours.
uo[1] rises at the wrong byte: put the scope or analyzer trigger there.

First form: a good memory must stay quiet, then three broken ones must each be found and shrunk.
"""

import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "bringup")]

import smoke  # noqa: E402  (also puts the SDK on the path)
from smoke import check, clear  # noqa: E402
from tessera import Tessera  # noqa: E402
from tessera.asm import assemble, assemble_file  # noqa: E402
from tessera.protocols import BugHunter, I2cEeprom  # noqa: E402
from tessera.regs import uio, uo  # noqa: E402

# (word of emulate/i2c_eeprom.tas, new instruction, what that breaks, steps left)
PLANTED = [(65, "nop", "reads repeat one byte", 1),
           (56, "nop", "the pointer byte is also stored as data", 1),
           (53, "and y, 254", "odd addresses are taken as even", 2)]


def hunt(dev, a, seconds, planted=None):
    """Returns the report, or None if nothing was found in time."""
    dev.link({})
    clear(dev, 0, 1, 2)
    if not a.eeprom:
        I2cEeprom(dev, 2, uio(0))
        if planted:
            dev.stop(1 << 2)
            words = list(assemble_file(I2cEeprom.program, ADDR=0x50))
            words[planted[0]] = assemble(planted[1])[0]
            dev.load(2, words)
            dev.start(1 << 2)
    h = BugHunter(dev, uio(0), uo(1), hz=a.hz, page=8 if a.eeprom else 256, poll=1000 if a.eeprom else 0,
                  steps=8 if a.model else 28)
    end = time.time() + seconds
    while time.time() < end:
        dev.model.tick(200_000) if a.model else time.sleep(0.05)
        if h.found():
            return h.report()
    return None


def text(r):
    return "nothing found" if r is None else f"{r['cases']} cases, {r['replays']} replays: {r['steps']}, " \
        f"expected {r['want']}, read {'refused' if r['got'] is None else r['got']}"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--eeprom", action="store_true")
    ap.add_argument("--mhz", type=float, default=60.0)
    ap.add_argument("--hz", type=int, default=400_000)
    ap.add_argument("--report", default="hunt_report.md")
    a = ap.parse_args()
    if not a.model and not a.port:
        ap.error("give --port or --model")
    dev = Tessera() if a.model else Tessera.serial(a.port, clock_hz=int(a.mhz * 1e6))
    if a.model:
        from tessera.bench import Bench, attach_model
        from tessera.devices import Bounce
        dev.t.clock_hz = int(a.mhz * 1e6)
        b = attach_model(Bench(), dev.model)
        b.net("sda", uio(0))
        b.net("scl", uio(1))
        b.add(Bounce("scl", 3))                     # as on the board
    if check("chip has data memory and links", dev.info()["version"] >= 6, str(dev.info())):
        r = hunt(dev, a, 5 if a.model else 60 if a.eeprom else 10)
        check("a real 24C02 raises no alarm" if a.eeprom else "a good memory raises no alarm", r is None, text(r))
        for p in [] if a.eeprom else PLANTED:
            r = hunt(dev, a, 240 if a.model else 10, p)
            # wrong data, not a refusal: a memory that never answers must not pass as found
            found = r is not None and r["got"] is not None and 0 < len(r["steps"]) <= p[3]
            check(f"planted: {p[2]}", found, text(r))
    with open(a.report, "w") as f:
        f.write(f"# Bug hunt, {'chip model' if a.model else 'Vaaman'} at {a.mhz:g} MHz\n\n| Check | Result | Detail |\n|---|---|---|\n")
        for name, good, detail in smoke.results:
            f.write(f"| {name} | {'pass' if good else 'FAIL'} | {detail} |\n")
    return 0 if all(r[1] for r in smoke.results) else 1


if __name__ == "__main__":
    sys.exit(main())
