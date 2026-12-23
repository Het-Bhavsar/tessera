# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""A wire nobody described, on the board: the chip hears a made-up device, finds its line code and its commands,
speaks them, and finds the bug in one of two units (hunt/README.md).

    python unknown_wire.py --port /dev/ttyACM0 --mhz 60 --same     # both boards FIRMWARE 1: nothing may be found
    python unknown_wire.py --port /dev/ttyACM0 --mhz 60            # board A FIRMWARE 2: the bug must be found
    python unknown_wire.py --verilog                               # the chip's Verilog and the C++ of the sketch (CI)

NOT YET RUN ON THE BOARD. Needs a bitstream with ISA v1 (VERSION 6).

Parts: two ESP32 boards (the first ESP32, WROOM-32) with wire_device/wire_device.ino, Arduino core 3.x. Board B
with CONTROLLER 1. Wires (Vaaman outer header), GND of the boards on pins 21 and 22:
  A: pin 5 (uo[1]) - GPIO16, pin 12 (ui[6]) - GPIO17
  B: pin 6 (uo[2]) - GPIO16, pin 14 (ui[7]) - GPIO17, pin 11 (ui[5]) - GPIO18, the wire to listen to
  pin 34 (uio[7]), the reset - GPIO4 of both; pin 17 (uio[6]), the trigger - scope, optional
None of these pins is used by the UART, I2C and Ethernet parts, so their wires can stay.

`solve` in hunt/blind/blind.py does the work. It is told the first byte of a frame, 4D, and the pins.
Writes unknown_wire_report.md."""

import argparse
import ctypes
import os
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "bringup"), os.path.join(HERE, "..", "..", "..", "hunt", "blind")]

import blind  # noqa: E402
import smoke  # noqa: E402
from smoke import check, clear  # noqa: E402
from tessera import Tessera  # noqa: E402
from tessera.protocols import LineHands  # noqa: E402
from tessera.regs import ui, uio  # noqa: E402

HEADER = os.path.join(HERE, "wire_device", "wire_device.h")
SYNC, CHIP_US = 0x4D, 5
blind.RX, blind.TRIGGER, blind.RESET = (ui(6), ui(7)), uio(6), uio(7)     # free on our board; reset = trigger + 1
# What the chip has to find out. Written here a second time; the check fails if it differs from the sketch.
CODE = {(0, 0): "1000", (0, 1): "1100", (1, 0): "1110", (1, 1): "1010"}
KINDS = {(3, ord("W")), (2, ord("R")), (1, ord("S")), (1, ord("V"))}


def differ(steps):
    """Would a unit with "register 5 reads as 4 straight after a write to 4" answer these steps differently?"""
    a, b, just = [0] * 16, [0] * 16, None
    for s in steps:
        if s[:1] == b"W" and len(s) == 3:
            a[s[1] & 15] = b[s[1] & 15] = s[2]
            just = s[1] & 15
            continue
        if s[:1] == b"R" and len(s) == 2 and (a[4] if just == 4 and s[1] & 15 == 5 else a[s[1] & 15]) != b[s[1] & 15]:
            return True
        just = None
    return False


def judge(found, clock_mhz, same):
    code, r = found.get("code"), found.get("report")
    want = sum(int(c) << (8 * p + 4 * b + i) for (p, b), v in CODE.items() for i, c in enumerate(v))
    if not check("line code", code and (code["table"], code["k"], code["toggle"]) == (want, 4, 0), str(CODE)):
        return
    speed = code["period"] / clock_mhz
    check("speed", abs(speed - CHIP_US) < 0.02 * CHIP_US, f"{speed:.3f} us per chip, the sketch says {CHIP_US}")
    kinds = {(f & 3, f >> 8 & 255) for f, _ in found.get("kinds", [])}
    check("commands", kinds == KINDS, ", ".join(f"{chr(c)} with {n - 1} bytes" for n, c in sorted(kinds)))
    if same:
        check("two good units, no alarm", "hands" in found and r is None)
        return
    steps = [LineHands.show(x) for x in r["steps"]] if r else []
    if check("the case shows the bug", bool(steps) and differ(steps), str(steps)):
        check("no step can be left out", not any(differ(steps[:k] + steps[k + 1:]) for k in range(len(steps))))


# ---------------- the sketch's own C++ on the chip's Verilog ----------------
def compile_device(folder):
    src, lib = os.path.join(folder, "d.cpp"), os.path.join(folder, "libdevice.so")
    with open(src, "w") as f:
        f.write(f'''#include "{HEADER}"
extern "C" {{
void *make() {{ return new wire::Device(); }}
void reset(void *d, int fw) {{ ((wire::Device *)d)->reset(fw); }}
size_t frame(void *d, const uint8_t *in, size_t n, uint8_t *out) {{ return ((wire::Device *)d)->frame(in, n, out); }}
size_t traffic(size_t k, uint8_t *out) {{ return wire::traffic(k, out); }}
}}''')
    subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror", "-O1", "-shared", "-fPIC", "-o", lib, src], check=True)
    lib = ctypes.CDLL(lib)
    lib.make.restype = ctypes.c_void_p
    lib.reset.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.frame.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]
    lib.frame.restype = lib.traffic.restype = ctypes.c_size_t
    lib.traffic.argtypes = [ctypes.c_size_t, ctypes.c_char_p]
    return lib


def parts(lib, chip):
    """The two ESP32 boards as outside parts: the pins are modelled, the logic is the sketch's."""
    import units
    quiet = int(re.search(r"int QUIET = (\d+)", open(HEADER).read())[1])

    class Sender(units.Part):
        def send(self, pin, runs):
            self.pin, self.runs, self.level = pin, list(runs), 0

        def step(self, now):
            """The next edge. False when the frame has been sent."""
            if not self.runs:
                return False
            self.level ^= 1
            self.drive[self.pin] = self.level
            self.wake = now + self.runs.pop(0) * chip
            return True

    class Board(Sender):
        def __init__(self, rx, tx, reset, firmware, think):
            super().__init__()
            self.rx, self.tx, self.reset, self.firmware, self.think = rx, tx, reset, firmware, think
            self.dev, self.edges, self.busy, self.drive[tx] = lib.make(), [], False, 0
            lib.reset(self.dev, firmware)

        def change(self, now, lv, old):
            if (lv & ~old) >> self.reset & 1:
                lib.reset(self.dev, self.firmware)
            if not self.busy and (lv ^ old) >> self.rx & 1:
                self.edges.append(now)
                self.wake = now + quiet * chip
            elif self.wake is None and self.edges:
                runs = [round((b - a) / chip) for a, b in zip(self.edges, self.edges[1:])] + [0]
                out = ctypes.create_string_buffer(256)
                n = lib.frame(self.dev, bytes(runs), len(runs), out)
                self.edges, self.busy = [], n > 0
                if n:
                    self.send(self.tx, out.raw[:n])
                    self.wake = now + self.think
            elif self.wake is None and self.busy:
                self.busy = self.step(now)

    class Talker(Sender):
        def __init__(self, pin, pause):
            super().__init__()
            self.k, self.pause, self.wake, self.drive[pin], self.runs, self.out = 0, pause, pause, 0, [], pin

        def change(self, now, lv, old):
            if self.wake is None and not self.step(now):
                out = ctypes.create_string_buffer(256)
                n = lib.traffic(self.k, out)
                self.send(self.out, out.raw[:n])
                self.k += 1
                self.wake = now + self.pause
    return Board, Talker


def verilog(a, folder, same):
    from rtl import RtlTransport
    t = RtlTransport()
    dev = Tessera(t)
    chip = round(CHIP_US * dev.clock_hz / 1e6)
    Board, Talker = parts(compile_device(folder), chip)
    t.add(Board(blind.TX[0], blind.RX[0], blind.RESET, 1 if same else 2, 6000))            # 100 us to think
    t.add(Board(blind.TX[1], blind.RX[1], blind.RESET, 1, 9000))
    t.add(Talker(blind.LISTEN, 5 * 60 * chip))
    end = []

    def clocks():
        end[:] = end or [t.now + (0.5 if same else 60) * dev.clock_hz]
        t.tick(500_000)
        return t.now < end[0]
    return dev, clocks


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--verilog", action="store_true")
    ap.add_argument("--same", action="store_true", help="both boards have FIRMWARE 1")
    ap.add_argument("--mhz", type=float, default=60.0)
    ap.add_argument("--seconds", type=float, help="how long to hunt (default 300, with --same 60)")
    ap.add_argument("--quiet", type=float, default=2000, help="microseconds without a new bit that end an answer")
    ap.add_argument("--report", default="unknown_wire_report.md")
    a = ap.parse_args()
    if not a.verilog and not a.port:
        ap.error("give --port or --verilog")
    lines = []

    def say(x):
        print(" ", x, flush=True)
        lines.append(x)
    if a.verilog:
        for same in (True, False):
            say("both units good" if same else "unit A with the bug")
            with tempfile.TemporaryDirectory() as folder:
                dev, clocks = verilog(a, folder, same)
                judge(blind.solve(dev, SYNC, clocks, say, quiet_us=400, reset_us=20, recover_us=200), 60, same)
    else:
        dev = Tessera.serial(a.port, clock_hz=int(a.mhz * 1e6))
        if check("chip has data memory and links", dev.info()["version"] >= 6, str(dev.info())):
            clear(dev, 0, 1, 2)
            end = []

            def clocks():
                end[:] = end or [time.time() + (a.seconds or (60 if a.same else 300))]
                time.sleep(0.05)
                return time.time() < end[0]
            judge(blind.solve(dev, SYNC, clocks, say, quiet_us=a.quiet, reset_us=20, recover_us=1000), a.mhz, a.same)
    with open(a.report, "w") as f:
        f.write(f"# A wire nobody described, {'Verilog and the C++ of the sketch' if a.verilog else 'Vaaman'} at {a.mhz:g} MHz\n\n"
                + "".join(f"- {x}\n" for x in lines) + "\n| Check | Result | Detail |\n|---|---|---|\n"
                + "".join(f"| {n} | {'pass' if good else 'FAIL'} | {d} |\n" for n, good, d in smoke.results))
    return 0 if all(r[1] for r in smoke.results) else 1


if __name__ == "__main__":
    sys.exit(main())
