# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""UART against a real part: a CP2102 USB-serial adapter, so the far end is Silicon Labs' UART.

    python uart.py --port /dev/ttyACM0 --uart /dev/ttyUSB0 --mhz 48 --la fx2lafw
    python uart.py --model                                  # chip model + a UART written from the 8N1 format

Wires (Vaaman outer header): CP2102 RXD - pin 18 (uo[7]), TXD - pin 29 (ui[3]), GND - pin 27.
The adapter's 3V3 and +5V pins stay empty: USB powers it.

Checks, at 115200, 460800 and 921600 baud, then writes uart_report.md:
  chip -> part   engine 1 sends every byte value, then random bytes
  part -> chip   engine 0 receives the same
  parallel       engine 1 sends a byte counter without the host, engine 0 receives random bytes and
                 engine 2 drives a WS2812 counter on uo[6], all at once. The adapter must see every
                 count; with --la the analyzer (channel D4 on uo[6]) checks every LED frame
"""

import argparse
import os
import random
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", d) for d in ("bringup", "capture")]

import smoke  # noqa: E402  (also puts the SDK on the path)
from demos import COUNTER_LED, COUNTER_UART, replay  # noqa: E402
from la import ModelLA, SigrokLA, to_clock_grid  # noqa: E402
from smoke import check, clear  # noqa: E402
from tessera import Tessera  # noqa: E402
from tessera.bench import Bench, Device, attach_model  # noqa: E402
from tessera.devices import Ws2812Chain  # noqa: E402
from tessera.protocols import UartRx, UartTx, Ws2812  # noqa: E402
from tessera.regs import pincfg, shiftcfg, ui, uo  # noqa: E402

TX, RX, LED = uo(7), ui(3), uo(6)
CHUNK = 64                      # bytes per bridge command


class ModelUart(Device):
    """The adapter on the chip model, with the part of pyserial's interface used here."""

    def __init__(self, dev):
        super().__init__()
        self.dev, self.drive = dev, {"to_chip": 1}
        self.out, self.got = [], bytearray()
        self.baudrate = 115200

    @property
    def baudrate(self):
        return self.baud

    @baudrate.setter
    def baudrate(self, baud):
        self.baud, self.bit = baud, self.dev.clock_hz / baud
        self.t_tx = self.t_rx = None

    def clock(self, lv, now):
        if self.t_tx is None and self.out:
            v = self.out.pop(0)
            self.t_tx, self.levels = now, [0] + [v >> k & 1 for k in range(8)] + [1]
        if self.t_tx is not None:
            k = int((now - self.t_tx) / self.bit)
            self.drive["to_chip"] = self.levels[k] if k < 10 else 1
            if k >= 10:
                self.t_tx = None
        if self.t_rx is None:
            if lv["from_chip"] == 0:
                self.t_rx, self.bits = now, []
        elif now - self.t_rx >= (len(self.bits) + 0.5) * self.bit:
            self.bits.append(lv["from_chip"])
            if len(self.bits) == 10:
                if self.bits[0] == 0 and self.bits[9] == 1:
                    self.got.append(sum(b << k for k, b in enumerate(self.bits[1:9])))
                self.t_rx = None

    def write(self, data):
        self.out += data

    def read(self, n):
        for _ in range(n * 12 + 100):
            if len(self.got) >= n:
                break
            self.dev.wait(int(self.bit))
        r, self.got = bytes(self.got[:n]), self.got[n:]
        return r

    def reset_input_buffer(self):
        self.got = bytearray()

    @property
    def in_waiting(self):
        return len(self.got)


def to_chip(dev, ser, data):
    """Bytes from the adapter into engine 0. On the board the bridge is already popping when the
    adapter starts: the RX FIFO holds 16 bytes, less than one USB delay at these rates."""
    got = []
    for i in range(0, len(data), CHUNK):
        part = data[i:i + CHUNK]
        if dev.model:
            ser.write(part)
            got += dev.drain(0, len(part))
            continue
        words, err = [], []

        def pop():
            try:
                words.extend(dev.drain(0, len(part), tries=60000))
            except Exception as e:
                err.append(e)
        th = threading.Thread(target=pop)
        th.start()
        time.sleep(0.003)
        ser.write(part)
        th.join()
        if err:
            raise err[0]
        got += words
    return bytes(w & 0xFF for w in got)


def differ(got, want):
    return sum(a != b for a, b in zip(got, want)) + abs(len(got) - len(want))


def quiet(dev, ser):
    """Read until nothing arrives for 0.3 s; returns the bytes thrown away. One buffer reset is not
    enough: on 21 Dec 2026 the adapter or its macOS driver still delivered thousands of old bytes
    after it, faster than the line can carry them, before the chip had sent any."""
    if dev.model:
        ser.reset_input_buffer()
        return 0
    old, last = 0, time.time()
    while time.time() - last < 0.3:
        n = len(ser.read(ser.in_waiting))
        if n:
            old, last = old + n, time.time()
        time.sleep(0.005)
    return old


def alone(dev, ser, baud, data):
    clear(dev, 0, 1, 2)
    tx = UartTx(dev, 1, TX, baud=baud)
    dev.wait(20 * tx.bit)                       # the line was low until now: let that pass
    old = quiet(dev, ser)
    got = b""
    for i in range(0, len(data), CHUNK):
        tx.write(data[i:i + CHUNK]) if dev.model else dev.t.push_words(1, list(data[i:i + CHUNK]))
        got += ser.read(len(data[i:i + CHUNK]))
    # the Windows driver of the adapter can hold the first 448 bytes back (31 Dec 2026): late is not lost
    got += ser.read(len(data) - len(got))
    check(f"{baud} baud, chip to part", got == data, f"{len(got)} of {len(data)} bytes, {differ(got, data)} wrong"
          f" ({old} old bytes discarded before the start)")
    UartRx(dev, 0, RX, baud=baud)
    got = to_chip(dev, ser, data)
    check(f"{baud} baud, part to chip", got == data, f"{len(got)} of {len(data)} bytes, {differ(got, data)} wrong")


def parallel(dev, ser, baud, seconds, rng, la, vcd):
    clear(dev, 0, 1, 2)
    bit, period = dev.clocks(baud), dev.clocks(10_000)
    dev.gpio(out=0)
    UartTx(dev, 1, TX, baud=baud)               # leaves the line idle high for the counter program
    UartRx(dev, 0, RX, baud=baud)
    dev.stop(0b010)
    dev.load(1, COUNTER_UART, BIT=bit)
    dev.configure(1, pin=pincfg(out_base=TX, out_count=1, set_base=TX, set_count=1),
                  shift=shiftcfg(out_right=1), mask=1 << TX)
    dev.load(2, COUNTER_LED, PERIOD=period)
    dev.configure(2, **Ws2812.regs(LED, round(dev.clock_hz * 400e-9)))
    dev.wait(20 * bit)
    quiet(dev, ser)
    if la:
        chan = LED if dev.model else "D4"
        # no trigger: waiting for one can lose the capture (BENCH.md)
        la.arm({"led": chan}, 0.25 + (0 if dev.model else la.settle), vcd)
    # the flush empties the line coder: bits left from a frame cut short would block engine 2
    dev.start(0b111, restart_mask=0b110, flush_mask=0b110)

    sent = got = b""
    counts = bytearray()
    end = time.time() + seconds
    while (len(sent) < 2 * CHUNK) if dev.model else (time.time() < end):
        part = rng.randbytes(CHUNK)
        sent += part
        got += to_chip(dev, ser, part)
        counts += ser.read(ser.in_waiting)
    dev.stop(0b111)
    if la:
        trans, stop = la.finish()
        if len(trans["led"]) < 2:
            raise RuntimeError("the analyzer did not deliver the capture: it stopped before engine 2 started")
    label = f"{baud} baud, parallel"
    bad = [k for k, v in enumerate(counts) if v != k & 0xFF]
    check(f"{label}: engine 1 to part", counts and not bad, f"{len(counts)} counter bytes, {len(bad)} wrong"
          + (f", from byte {bad[0]} to {bad[-1]}: {counts[bad[0]:bad[0] + 8].hex(' ')} ..." if bad else ""))
    check(f"{label}: part to engine 0", got == sent, f"{len(got)} of {len(sent)} bytes, {differ(got, sent)} wrong")
    if la:
        sig = to_clock_grid(trans["led"], stop, dev.clock_hz)
        leds = replay(Ws2812Chain("led", 1, clock_hz=dev.clock_hz), "led", sig)
        n = [g << 16 | r << 8 | b for ((r, g, b),) in leds.frames]
        ok = len(n) > 0 and n == list(range(len(n))) and not leds.errors
        check(f"{label}: engine 2 LED frames", ok,
              f"{len(n)} frames captured, in order with none missing: {n == list(range(len(n)))}, "
              f"{len(leds.errors)} timing errors")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", help="Pico 2 bridge serial port")
    ap.add_argument("--uart", help="CP2102 serial port")
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--mhz", type=float, default=60.0, help="chip clock the FPGA was built for")
    ap.add_argument("--la", help="sigrok driver, e.g. fx2lafw: also check engine 2 on the analyzer")
    ap.add_argument("--rate", type=int, default=8_000_000, help="analyzer samples per second")
    ap.add_argument("--seconds", type=float, default=10, help="length of each parallel run")
    ap.add_argument("--vcd", default="uart_parallel", help="capture file prefix")
    ap.add_argument("--report", default="uart_report.md")
    a = ap.parse_args()
    if not (a.model or (a.port and a.uart)):
        ap.error("give --port and --uart (hardware) or --model")
    clock_hz = int(a.mhz * 1e6)
    if a.model:
        dev = Tessera()
        dev.t.clock_hz = clock_hz
        bench = attach_model(Bench(), dev.model)
        bench.net("from_chip", [TX])
        bench.net("to_chip", [RX])
        ser, la = bench.add(ModelUart(dev)), ModelLA(dev, clock_hz=clock_hz)
    else:
        import serial
        dev = Tessera.serial(a.port, clock_hz=clock_hz, spi_hz=clock_hz // 8)
        ser, la = serial.Serial(a.uart, 115200, timeout=1), SigrokLA(a.la, a.rate, settle=0.12) if a.la else None
    dev.info()                                  # stops here if the FPGA is not loaded
    rng = random.Random(1)
    data = bytes(range(256)) + rng.randbytes(0 if a.model else 3840)
    for baud in (921600,) if a.model else (115200, 460800, 921600):
        ser.baudrate = baud
        for test, args in ((alone, (data,)), (parallel, (a.seconds, rng, la, f"{a.vcd}_{baud}.vcd"))):
            try:
                for left in (4, 3, 2, 1, 0):    # again only if nothing was recorded, never after a wrong result
                    try:
                        test(dev, ser, baud, *args)
                        break
                    except RuntimeError as e:
                        if "did not deliver" not in str(e) or not left:
                            raise
            except Exception as e:              # report it and go on with the next check
                if getattr(la, "proc", None) and la.proc.poll() is None:
                    la.proc.kill()              # a stuck capture would keep the analyzer busy
                check(f"{baud} baud, {test.__name__}", False, f"{type(e).__name__}: {e}")
    smoke.report(a.report, "UART with a CP2102 adapter" + (" (chip model)" if a.model else ""))
    sys.exit(0 if all(ok for _, ok, _ in smoke.results) else 1)


if __name__ == "__main__":
    main()
