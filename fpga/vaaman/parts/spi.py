# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""SPI both ways on real pins: engine 1 is the host, engine 0 the device, joined by four jumpers.

    python spi.py --port /dev/ttyACM0 --mhz 60
    python spi.py --model                       # chip model (CI)

Wires (Vaaman outer header), one jumper each:
  CS_N  pin 5 (uo[1])   - pin 11 (ui[5])      the jumper of smoke.py --jumper-in 5
  MOSI  pin 6 (uo[2])   - pin 12 (ui[6])
  SCK   pin 24 (uo[3])  - pin 14 (ui[7])
  MISO  pin 13 (uo[4])  - pin 25 (uio[3])
None of them is used by the UART, I2C or Ethernet wires, so those can stay.

Checks, then writes spi_report.md: in modes 0 to 3, at 1.875 and 2.5 MHz SCK (the device program's limit),
random frames of 1 to 16 bytes. The device must get every byte the host sent, the host every byte the device
answered. Last, with CS_N high the device must hear nothing.
Both ends are ours, so this proves the pins and the programs, not that another maker's part agrees."""

import argparse
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "bringup")]

import smoke  # noqa: E402  (also puts the SDK on the path)
from smoke import check, clear  # noqa: E402
from tessera import Tessera, TesseraError  # noqa: E402
from tessera.protocols import SpiHost, SpiTarget  # noqa: E402
from tessera.regs import ui, uio, uo  # noqa: E402

CS_OUT, MOSI_OUT, SCK_OUT, MISO_OUT = uo(1), uo(2), uo(3), uo(4)
CS_IN, MOSI_IN, SCK_IN, MISO_IN = ui(5), ui(6), ui(7), uio(3)


def start(dev, mode, hz):
    dev.gpio(out=1 << CS_OUT)
    clear(dev, 0, 1, 2)
    host = SpiHost(dev, 1, mosi=MOSI_OUT, sck=SCK_OUT, miso=MISO_IN, hz=hz, mode=mode)
    return host, SpiTarget(dev, 0, MOSI_IN, SCK_IN, CS_IN, MISO_OUT, mode=mode)


def frame(dev, host, device, sent, answer):
    """One frame. Returns what the host and the device received."""
    device.reply(answer[:1])                    # the device fetches each answer one byte ahead
    dev.gpio(out=0)
    at_host = at_device = b""
    for k in range(len(sent)):
        device.reply(answer[k + 1:k + 2])
        at_host += host.transfer(sent[k:k + 1])
        at_device += device.received(1)
    dev.gpio(out=1 << CS_OUT)
    return at_host, at_device


def run(dev, mode, hz, frames, rng):
    host, device = start(dev, mode, hz)
    good = total = 0
    note = ""
    for _ in range(frames):
        n = rng.randint(1, 16)
        sent, answer = rng.randbytes(n), rng.randbytes(n)
        total += n
        try:
            at_host, at_device = frame(dev, host, device, sent, answer)
        except TesseraError as e:
            note = f"; stopped: {e}"
            break
        good += sum(a == b and c == d for a, b, c, d in zip(at_host, answer, at_device, sent))
        if not note and (at_host, at_device) != (answer, sent):
            note = (f"; first bad frame: host sent {sent.hex()}, device got {at_device.hex()}; "
                    f"device answered {answer.hex()}, host got {at_host.hex()}")
    check(f"mode {mode}, {dev.clock_hz / host.half / 2e6:g} MHz", good == total and not note,
          f"{good} of {total} bytes right both ways, {frames} frames{note}")


def unselected(dev):
    host, _ = start(dev, 0, 2_500_000)
    host.transfer(b"\xa5\x3c")
    n = dev.status(0)["rx_count"]
    check("CS_N high: the device hears nothing", n == 0, f"{n} bytes received")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--mhz", type=float, default=60.0)
    ap.add_argument("--frames", type=int, help="for each mode and speed; default 50, on the model 4")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--report", default="spi_report.md")
    a = ap.parse_args()
    if not a.model and not a.port:
        ap.error("give --port or --model")
    if a.model:
        from tessera.bench import Bench, attach_model
        dev = Tessera()
        b = attach_model(Bench(), dev.model)
        for name, pins in (("cs", [CS_OUT, CS_IN]), ("mosi", [MOSI_OUT, MOSI_IN]),
                           ("sck", [SCK_OUT, SCK_IN]), ("miso", [MISO_OUT, MISO_IN])):
            b.net(name, pins, push_pull=True)
    else:
        dev = Tessera.serial(a.port, clock_hz=int(a.mhz * 1e6), spi_hz=6_000_000)
    rng = random.Random(a.seed)
    for mode in range(4):
        for hz in (1_875_000, 2_500_000):
            run(dev, mode, hz, a.frames or (4 if a.model else 50), rng)
    unselected(dev)
    clear(dev, 0, 1, 2)
    smoke.report(a.report, "SPI both ways on the pins")
    sys.exit(0 if all(ok for _, ok, _ in smoke.results) else 1)


if __name__ == "__main__":
    main()
