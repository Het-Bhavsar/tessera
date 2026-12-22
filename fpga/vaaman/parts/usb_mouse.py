# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Plug the chip into a real computer: it appears as a USB mouse and draws squares by itself.

    python usb_mouse.py --port /dev/ttyACM0 --mhz 60     # load it, then plug the cable in
    python usb_mouse.py --model                          # chip model + a USB host model (CI)

NOT YET RUN ON THE BOARD. Needs a bitstream with ISA v1 (VERSION 6). Use an old USB cable cut open and
a USB hub between it and the computer, so that a wiring mistake costs a hub and not a laptop port.

Wires (Vaaman outer header, all 3.3 V logic):
  D- (white)   33 ohm to pin 31 (uio[0]), and 1.5 kohm from D- to 3.3 V (this says "low speed")
  D+ (green)   33 ohm to pin 35 (uio[1]), and 1 kohm from D+ to GND: the FPGA's weak pull-ups on uio
               would otherwise lift D+ against the computer's own 15 kohm pull-down
  GND (black)  GND
  5 V (red)    NOT connected: cut it back and tape it
Take the I2C pull-up resistors off uio[0] and uio[1] first.

Engine 1 is the USB device and engine 2 plays the path from its memory, so after loading, the Pico 2
only has to stay powered (it holds the reset line); no command is sent.

On Linux, what to send back: `dmesg | tail -20`, `lsusb -v -d 1209:0001`, the usb_mouse_report.md
this writes, a photo of the wiring, and a screen recording of the pointer.
"""

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "bringup")]

import smoke  # noqa: E402  (also puts the SDK on the path)
from smoke import check, clear  # noqa: E402
from tessera import Tessera  # noqa: E402
from tessera.protocols import UsbDevice  # noqa: E402
from tessera.regs import uio  # noqa: E402

SIDE = 25                                       # steps a side; 4 sides must fit in 190 words
SQUARE = [(0, 4, 0)] * SIDE + [(0, 0, 4)] * SIDE + [(0, -4, 0)] * SIDE + [(0, 0, -4)] * SIDE


def on_the_model(dev, mhz):
    from tessera.bench import Bench, attach_model
    from tessera.devices import UsbHostController
    b = attach_model(Bench(), dev.model)
    b.net("dm", uio(0), pull=1, push_pull=True)
    b.net("dp", uio(1), pull=0, push_pull=True)
    return b.add(UsbHostController("dp", "dm", round(mhz * 1e6 / 1.5e6)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--mhz", type=float, default=60.0)
    ap.add_argument("--report", default="usb_mouse_report.md")
    a = ap.parse_args()
    if not a.model and not a.port:
        ap.error("give --port or --model")
    dev = Tessera() if a.model else Tessera.serial(a.port, clock_hz=int(a.mhz * 1e6))
    if a.model:
        dev.t.clock_hz = int(a.mhz * 1e6)
    host = on_the_model(dev, a.mhz) if a.model else None
    ok = check("chip has data memory and links", dev.info()["version"] >= 6, str(dev.info()))
    if ok:
        dev.link({})
        clear(dev, 0, 1, 2)
        UsbDevice(dev, 1, uio(0))
        UsbDevice.play(dev, 2, 1, SQUARE)
        check("programs loaded and running", all(dev.status(e)["valid"] or dev.status(e)["stalled"]
                                                 for e in (1, 2)), "engine 1 USB, engine 2 path")
    if ok and a.model:
        def script(h):
            got = yield from h.enumerate()
            out = []
            while len(out) < 8:
                r = yield from h.interrupt_in(1)
                if r:
                    out.append(r)
                yield from h.idle(40)
            return got, out
        host.run(script)
        while host.busy():
            dev.model.tick(1000)
        got, out = host.result if host.error is None else ({}, [])
        check("enumeration (host model)", got.get("product") == "Tessera", str(host.error or got.get("product")))
        check("pointer moves (host model)", out == [bytes([0, 4, 0])] * 8, f"{len(out)} reports")
    elif ok:
        print("\nPlug the cable into the hub now. The pointer should draw squares.")
    with open(a.report, "w") as f:
        f.write(f"# USB mouse, {'chip model' if a.model else 'Vaaman'} at {a.mhz:g} MHz\n\n| Check | Result | Detail |\n|---|---|---|\n")
        for name, good, detail in smoke.results:
            f.write(f"| {name} | {'pass' if good else 'FAIL'} | {detail} |\n")
    return 0 if all(r[1] for r in smoke.results) else 1


if __name__ == "__main__":
    sys.exit(main())
