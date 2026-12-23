# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Two firmware versions, one question: what is the shortest sequence they answer differently?

    python twin.py --port /dev/ttyACM0 --mhz 60     # two ESP32 boards
    python twin.py --verilog                        # the chip's Verilog and the same two devices in Python (CI)

NOT YET RUN ON THE BOARD. Needs a bitstream with ISA v1 (VERSION 6).

Parts: two ESP32 boards with meter/meter.ino from this folder, board A with FIRMWARE 2, board B with FIRMWARE 1.
Wires (Vaaman outer header), GND of both boards on pin 27:
  A: pin 5 (uo[1]) - GPIO16, pin 29 (ui[3]) - GPIO17
  B: pin 6 (uo[2]) - GPIO16, pin 9 (ui[4]) - GPIO17
  pin 35 (uio[1]), the reset - GPIO4 of both; pin 31 (uio[0]), the trigger - scope, optional

Run it once with --same, both boards on FIRMWARE 1: no alarm may come. Then put FIRMWARE 2 on A and run it
without --same: the chip must find a sequence and cut it down. Writes twin_report.md.
"""

import argparse
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "bringup"), os.path.join(HERE, "..", "..", "..", "hunt")]

import smoke  # noqa: E402  (also puts the SDK on the path)
from smoke import check, clear  # noqa: E402
from tessera import Tessera  # noqa: E402
from tessera.protocols import TwinHunter, UartHands  # noqa: E402
from tessera.regs import ui, uio, uo  # noqa: E402

word = UartHands.word
RANDOM = [(word(b"W\0\0"), 0xFF070000), (word(b"W\0\0"), 0x1F070000), (word(b"W\0\0"), 0x1F070000)] \
    + [(word(b"R\0"), 0x070000)] * 3 + [(word(b"S"), 0), (word(b"X"), 0)]
EDITS = [0x00FFFFFF, 0xFF00FFFF]


def text(r):
    if r is None:
        return "nothing found"
    steps = [f"{s[:1].decode()}{''.join(f' {b}' for b in s[1:])}" for s in map(UartHands.show, r["steps"])]
    return f"{r['cases']} cases, {r['runs']} runs: {', '.join(steps)}; A answered {r['unit']:08x}, B {r['opinion']:08x}"


def hunt(dev, a, wait, seconds):
    clear(dev, 0, 1, 2)
    h = TwinHunter(dev, UartHands(uo(1), ui(3), a.baud, a.quiet), UartHands(uo(2), ui(4), a.baud, a.quiet),
                   RANDOM, edits=EDITS, trigger=uio(0), reset_us=20, recover_us=200)
    end = time.time() + seconds
    while time.time() < end:
        wait()
        if h.found():
            return h.report()
    return None


def verilog(a, first):
    from rtl import RtlTransport
    from units import Meter, UartUnit
    t = RtlTransport()
    dev = Tessera(t)
    bit = round(dev.clock_hz / a.baud)
    t.add(UartUnit(first(), uo(1), ui(3), uio(1), bit))
    t.add(UartUnit(Meter(), uo(2), ui(4), uio(1), bit, think=900))
    return dev, lambda: t.tick(200_000)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--verilog", action="store_true")
    ap.add_argument("--same", action="store_true", help="both boards have the same firmware")
    ap.add_argument("--mhz", type=float, default=60.0)
    ap.add_argument("--baud", type=int)
    ap.add_argument("--quiet", type=float, help="microseconds of silence that end an answer")
    ap.add_argument("--report", default="twin_report.md")
    a = ap.parse_args()
    if not a.verilog and not a.port:
        ap.error("give --port or --verilog")
    a.baud = a.baud or (1_000_000 if a.verilog else 460_800)
    a.quiet = a.quiet or (40 if a.verilog else 2000)
    if a.verilog:
        from units import Meter, MeterEatsReturn
        dev, wait = verilog(a, Meter)
        r = hunt(dev, a, wait, 10)
        check("same firmware twice raises no alarm", r is None, text(r))
        dev, wait = verilog(a, MeterEatsReturn)
        r = hunt(dev, a, wait, 300)
        check("firmware 2 against firmware 1", r is not None, text(r))
    else:
        dev = Tessera.serial(a.port, clock_hz=int(a.mhz * 1e6))
        if check("chip has data memory and links", dev.info()["version"] >= 6, str(dev.info())):
            r = hunt(dev, a, lambda: time.sleep(0.05), 60 if a.same else 300)
            if a.same:
                check("same firmware twice raises no alarm", r is None, text(r))
            else:
                check("firmware 2 against firmware 1", r is not None, text(r))
    with open(a.report, "w") as f:
        f.write(f"# Two firmware versions, {'Verilog' if a.verilog else 'Vaaman'} at {a.mhz:g} MHz\n\n"
                "| Check | Result | Detail |\n|---|---|---|\n")
        for name, good, detail in smoke.results:
            f.write(f"| {name} | {'pass' if good else 'FAIL'} | {detail} |\n")
    return 0 if all(r[1] for r in smoke.results) else 1


if __name__ == "__main__":
    sys.exit(main())
