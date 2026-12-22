# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""I2C both ways between Tessera and the Pico 2's own I2C block (RP2350 hardware, its own clock).

    python i2c.py --port /dev/ttyACM0 --mhz 60
    python i2c.py --model                       # chip model + device models (CI)

Needs bridge 3.2. Wires: 4.7 kohm pull-ups to 3.3 V on SDA = pin 31 (uio[0]) and SCL = pin 35 (uio[1]) of the
Vaaman outer header; Pico GP16 to SDA, GP17 to SCL. The Pico stays the USB bridge at the same time.

Checks at each bit rate, then writes i2c_report.md:
  wrong address      Tessera calls an address nobody has: no ACK
  Tessera to Pico    Tessera writes random bytes to the Pico's 256-byte memory and reads them back; the
                     memory is also read over USB, which does not use the I2C wires
  Pico, wrong addr.  the Pico calls an address nobody has: no ACK
  Pico reads         an engine plays a memory with known random contents; the Pico reads all of it
  Pico to Tessera    the Pico writes random bytes to that engine and reads them back
"""

import argparse
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "bringup")]

import smoke  # noqa: E402  (also puts the SDK on the path)
from smoke import check, clear  # noqa: E402
from tessera import Tessera  # noqa: E402
from tessera.protocols import I2cBus, I2cEeprom  # noqa: E402
from tessera.regs import uio  # noqa: E402

SDA, SCL, ADDR, NOBODY = uio(0), uio(1), 0x50, 0x2A


class Pico:
    """The far end on the board: the bridge's T, M and C commands."""

    def __init__(self, dev):
        self.cmd = dev.t._cmd

    def target(self, addr):
        self.cmd(f"T {addr:x}")

    def mem(self):
        return bytes.fromhex(self.cmd("M 0 100"))

    def transfer(self, hz, addr, tx, n):
        """The bytes read, or None if somebody did not acknowledge."""
        try:
            r = self.cmd(f"C {hz:x} {addr:x} {n:x} " + " ".join(f"{b:x}" for b in tx))
        except IOError as e:
            if "nack" in str(e):
                return None
            raise
        return bytes.fromhex(r[1:])


class PicoModel:
    """The same far end beside the chip model."""

    def __init__(self, dev):
        from tessera.bench import Bench, attach_model
        self.dev, self.b, self.part = dev, attach_model(Bench(), dev.model), None
        self.b.net("sda", SDA)
        self.b.net("scl", SCL)

    def target(self, addr):
        from tessera.devices import I2cPart, MemoryPart
        if self.part:
            self.b.devices.remove(self.part)
        self.part = self.b.add(I2cPart("sda", "scl", addr, MemoryPart())) if addr else None

    def mem(self):
        return bytes(self.part.part.mem)

    def transfer(self, hz, addr, tx, n):
        from tessera.devices import Bounce, I2cHostDevice
        ops = [("start",), ("w", addr << 1)] + [("w", b) for b in tx] if tx else []
        if n:
            ops += [("start",), ("w", addr << 1 | 1)] + [("r", int(k == n - 1)) for k in range(n)]
        host = self.b.add(I2cHostDevice("sda", "scl", half=self.dev.clocks(2 * hz)))
        bounce = self.b.add(Bounce("scl", 3))           # as on the board; only here, because I2cPart
        host.run(ops + [("stop",)])                     # has no spike filter and the RP2350 has one
        while host.busy():
            self.dev.model.tick(500)
        self.b.devices.remove(host)
        self.b.devices.remove(bounce)
        got = host.results[0]
        acks, data = got[:len(got) - n], got[len(got) - n:]
        return bytes(data) if all(acks) else None


def tessera_controls(dev, pico, hz, rounds, rng):
    label = f"{hz // 1000} kHz"
    clear(dev, 0, 1, 2)
    pico.target(ADDR)
    bus = I2cBus(dev, 1, SDA, SCL, hz=hz)
    acks = [bus.write(NOBODY, b"\0")[0] for _ in range(rounds)]
    check(f"{label}, Tessera calls a wrong address", not any(acks), f"{sum(acks)} of {rounds} acknowledged")
    want, good = bytearray(b"\xff" * 256), 0
    for _ in range(rounds):
        a, data = rng.randrange(256), bytes(rng.getrandbits(8) for _ in range(rng.randint(1, 8)))
        for k, b in enumerate(data):
            want[(a + k) & 255] = b
        good += all(bus.write(ADDR, bytes([a]) + data)) and bus.read_reg(ADDR, a, len(data)) == data
    wrong = sum(p != q for p, q in zip(pico.mem(), want))
    check(f"{label}, Tessera to Pico and back", good == rounds and not wrong,
          f"{good} of {rounds} rounds right; {wrong} of 256 bytes wrong in the Pico's memory, read over USB")
    pico.target(0)


def pico_controls(dev, pico, hz, rounds, rng):
    label = f"{hz // 1000} kHz"
    clear(dev, 0, 1, 2)
    want = bytearray(rng.getrandbits(8) for _ in range(256))
    I2cEeprom(dev, 2, SDA, addr=ADDR, contents=want)
    acks = sum(pico.transfer(hz, NOBODY, b"\0", 0) is not None for _ in range(rounds))
    check(f"{label}, Pico calls a wrong address", not acks, f"{acks} of {rounds} acknowledged")
    got = pico.transfer(hz, ADDR, b"\0", 256)
    wrong = 256 if got is None else sum(p != q for p, q in zip(got, want))
    check(f"{label}, Pico reads Tessera's memory", not wrong, f"{wrong} of 256 bytes wrong")
    good = 0
    for _ in range(rounds):
        a, data = rng.randrange(256), bytes(rng.getrandbits(8) for _ in range(rng.randint(1, 8)))
        for k, b in enumerate(data):
            want[(a + k) & 255] = b
        good += pico.transfer(hz, ADDR, bytes([a]) + data, 0) is not None \
            and pico.transfer(hz, ADDR, bytes([a]), len(data)) == data
    got = pico.transfer(hz, ADDR, b"\0", 256)
    wrong = 256 if got is None else sum(p != q for p, q in zip(got, want))
    check(f"{label}, Pico to Tessera and back", good == rounds and not wrong,
          f"{good} of {rounds} rounds right; {wrong} of 256 bytes wrong at the end")
    clear(dev, 2)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--mhz", type=float, default=60.0)
    ap.add_argument("--rates", type=int, nargs="+", default=[100_000, 400_000])
    ap.add_argument("--rounds", type=int, help="default 200, on the model 3")
    ap.add_argument("--report", default="i2c_report.md")
    a = ap.parse_args()
    if not a.model and not a.port:
        ap.error("give --port or --model")
    rounds, clock_hz = a.rounds or (3 if a.model else 200), int(a.mhz * 1e6)
    dev = Tessera() if a.model else Tessera.serial(a.port, clock_hz=clock_hz, spi_hz=clock_hz // 8)
    if a.model:
        dev.t.clock_hz = clock_hz
    pico = PicoModel(dev) if a.model else Pico(dev)
    rng = random.Random(1)
    try:
        for hz in a.rates:
            tessera_controls(dev, pico, hz, rounds, rng)
            pico_controls(dev, pico, hz, rounds, rng)
        pico.target(0)
    except Exception as e:                      # a lost link still leaves a report
        check("run", False, f"{type(e).__name__}: {e}")
    smoke.report(a.report, "I2C with the Pico 2")
    return 0 if all(ok for _, ok, _ in smoke.results) else 1


if __name__ == "__main__":
    sys.exit(main())
