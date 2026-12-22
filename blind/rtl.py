# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""The chip's Verilog behind the SDK: Tessera(RtlTransport()) runs any driver on it, at about a million
clocks a second. Host accesses go through the SPI pins. Outside devices (Part) work on pin changes and
timers; every pin change is recorded, for sigrok."""
import ctypes
import os
import subprocess

from tessera.transport import Transport

HERE = os.path.dirname(os.path.abspath(__file__))
HOST = 0b111 | 1 << 8                            # SCK, CS_N, MOSI, MISO


class Part:
    """An outside device. `change(now, lv, old)` runs after every pin change and at `self.wake`
    (a time in clocks, or None). `drive` maps a pin to 0, 1 or None (let go)."""
    wake = None

    def __init__(self):
        self.drive = {}

    def change(self, now, lv, old):
        pass


class RtlTransport(Transport):
    def __init__(self, clock_hz=60_000_000):
        self.clock_hz = clock_hz
        lib = self.lib = ctypes.CDLL(os.path.join(HERE, "build", "librtl.so"))
        lib.rtl_new.restype = ctypes.c_void_p
        lib.rtl_run.restype = ctypes.c_uint64
        lib.rtl_run.argtypes = [ctypes.c_void_p, ctypes.c_uint64, ctypes.c_uint32]
        lib.rtl_level.argtypes = [ctypes.c_void_p]
        lib.rtl_outside.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        self.h = lib.rtl_new()
        self.now, self.parts, self.host = 0, [], 0b010
        self.level = 0
        self.log = []                            # (clock, 24 pin levels)
        self._outside()

    def add(self, part):
        self.parts.append(part)
        return part

    def _outside(self):
        v = 0xFFFFF8 | self.host
        for p in self.parts:
            for pin, lv in p.drive.items():
                if lv == 0:
                    v &= ~(1 << pin)
        self.lib.rtl_outside(self.h, v)
        self._note()

    def _note(self):
        lv = self.lib.rtl_level(self.h)
        if (lv ^ self.level) & ~HOST or not self.log:
            self.log.append((self.now, lv))
        self.level = lv

    def tick(self, n):
        end = self.now + n
        while self.now < end:
            stop = min([end] + [p.wake for p in self.parts if p.wake is not None and p.wake > self.now])
            old = self.level
            self.now += self.lib.rtl_run(self.h, stop - self.now, 0xFFFFFF & ~HOST)
            self._note()
            if self.parts:
                self._tell(old)

    def _tell(self, old):
        for _ in range(4):                       # a device's answer may be news to another
            now, seen = self.level, False
            for p in self.parts:
                due = p.wake is not None and p.wake <= self.now
                if due:
                    p.wake = None
                if due or (now ^ old) & ~HOST:
                    p.change(self.now, now, old)
                    seen = True
            if not seen:
                return
            old = now
            self._outside()
            if self.level == old:
                return

    # ---- the host port, one SPI frame per access ----
    def frame(self, addr, value=None):
        f = ((0x80 | addr) << 32 | value & 0xFFFFFFFF) if value is not None else addr << 32
        r = 0
        self._pin(1, 0, 8)
        for i in range(39, -1, -1):
            self._pin(2, f >> i & 1, 4)
            r = r << 1 | self.lib.rtl_level(self.h) >> 8 & 1
            self._pin(0, 1, 4)
            self._pin(0, 0, 0)
        self.tick(8)
        self._pin(1, 1, 16)
        return r >> 32, r & 0xFFFFFFFF

    def _pin(self, bit, v, clocks):
        self.host = self.host & ~(1 << bit) | v << bit
        self._outside()
        if clocks:
            self.tick(clocks)

    def read(self, addr):
        return self.frame(addr)[1]

    def write(self, addr, value):
        self.frame(addr, value)

    def wait_clocks(self, n):
        self.tick(int(n))


def sigrok(log, end, pins, decoder, options="", classes=None, start=0, hz=60_000_000, every=1, name=None):
    """What sigrok's decoder reads in a recording. pins: {decoder channel: chip pin}. Returns the
    annotation texts in order; `classes` keeps only some annotation classes."""
    names = list(pins)
    rows = bytearray()
    prev_t, prev = start, None
    for t, lv in log + [(end, None)]:
        if prev is not None and t > prev_t:
            n = t // every - prev_t // every
            rows += bytes([prev]) * n
        if lv is None:
            break
        v = sum((lv >> pins[c] & 1) << i for i, c in enumerate(names))
        prev, prev_t = v, max(t, start)
    path = os.path.join(HERE, "build", f"{name or decoder}.bin")
    with open(path, "wb") as f:
        f.write(rows)
    chans = ":".join(f"{c}={i}" for i, c in enumerate(names))
    spec = f"{decoder}:{chans}" + (f":{options}" if options else "")
    cmd = ["sigrok-cli", "-i", path, "-I", f"binary:numchannels={max(8, len(names))}:samplerate={round(hz / every)}",
           "-P", spec]
    if classes:
        cmd += ["-A", f"{decoder}={classes}"]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode or "rror" in p.stderr:
        raise RuntimeError(f"sigrok-cli: {p.stderr.strip()}")
    out = []
    for line in p.stdout.splitlines():
        out.append(line.split(": ", 1)[1])       # drop "decoder-1: "
    return out
