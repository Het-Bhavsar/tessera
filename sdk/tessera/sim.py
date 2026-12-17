# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Simulation helpers for the chip model: pin recorders, a VCD writer and simple models of
the outside world (loopback wires, open-drain buses), so protocol programs can be developed
and checked in Python before touching RTL or hardware."""


class Recorder:
    """Records pins every clock: rec = Recorder(dev.model, {"tx": uo(1)})."""

    def __init__(self, model, pins):
        self.pins = dict(pins)
        self.samples = {name: [] for name in self.pins}
        self.on = True
        model.watch(self._sample)

    def _sample(self, m):
        if self.on:
            for name, p in self.pins.items():
                self.samples[name].append(m.pin(p))

    def __getitem__(self, name):
        return self.samples[name]

    def stop(self):
        self.on = False

    def write_vcd(self, path, clock_ns=1e9 / 60e6):
        """Write the recorded pins as a VCD file for GTKWave / Surfer."""
        ids = {name: chr(33 + i) for i, name in enumerate(self.pins)}
        n = max((len(s) for s in self.samples.values()), default=0)
        with open(path, "w") as f:
            f.write("$timescale 1ps $end\n$scope module tessera $end\n")
            for name, i in ids.items():
                f.write(f"$var wire 1 {i} {name} $end\n")
            f.write("$upscope $end\n$enddefinitions $end\n")
            last = {}
            for t in range(n):
                changes = [(name, s[t]) for name, s in self.samples.items() if last.get(name) != s[t]]
                if changes:
                    f.write(f"#{round(t * clock_ns * 1000)}\n")
                    for name, v in changes:
                        f.write(f"{v}{ids[name]}\n")
                        last[name] = v


def wire(model, src_pin, dst_ui_bit):
    """Connect an output pin to a ui input every clock (loopback)."""
    model.watch(lambda m: m.set_ui(dst_ui_bit, m.pin(src_pin)))


def open_drain_bus(model, drivers, to_ui=None, to_uio=None, extra=None):
    """Wired-AND bus with a pull-up: low if any listed uio pin drives low (or extra(m) is 0).
    The level is fed back to a ui bit and/or uio bits. Returns a list of bus levels per clock."""
    trace = []

    def step(m):
        low = any((m.uio_oe >> (d - 16)) & 1 and not (m.uio_out >> (d - 16)) & 1 for d in drivers)
        if extra is not None and extra(m) == 0:
            low = True
        level = 0 if low else 1
        if to_ui is not None:
            m.set_ui(to_ui, level)
        for b in (to_uio or []):
            m.uio_in = (m.uio_in & ~(1 << (b - 16))) | (level << (b - 16))
        trace.append(level)
    model.watch(step)
    return trace


class UartSource:
    """Drives 8N1 frames into a ui pin of the chip model (an outside transmitter)."""

    def __init__(self, model, ui_bit, bit_clocks, data, gap=2, idle=1):
        self.frames = [b for byte in data for b in [0] + [(byte >> k) & 1 for k in range(8)] + [1] * gap]
        self.bit, self.k, self.ui = bit_clocks, 0, ui_bit
        model.set_ui(ui_bit, idle)
        model.watch(self._step)

    def _step(self, m):
        i = self.k // self.bit
        if i < len(self.frames):
            m.set_ui(self.ui, self.frames[i])
        self.k += 1


class I2cTarget:
    """An I2C target on open-drain SDA/SCL (uio pins) with a pull-up: ACKs its address and
    every byte after it, records bytes, START and STOP. Uses the chip's uio drivers only."""

    def __init__(self, model, sda, scl, addr7):
        self.sda_b, self.scl_b, self.addr = sda - 16, scl - 16, addr7
        self.bytes, self.starts, self.stops = [], 0, 0
        self._bits, self._count, self._ack, self._sel = [], 0, False, False
        self._prev = (1, 1)
        model.watch(self._step)

    def _line(self, m, b):
        return 0 if ((m.uio_oe >> b) & 1 and not (m.uio_out >> b) & 1) else 1

    def _step(self, m):
        sda = 0 if (self._line(m, self.sda_b) == 0 or self._ack) else 1
        scl = self._line(m, self.scl_b)
        m.uio_in = (m.uio_in & ~((1 << self.sda_b) | (1 << self.scl_b))) | sda << self.sda_b | scl << self.scl_b
        psda, pscl = self._prev
        if scl and pscl and psda and not sda:              # START
            self.starts += 1
            self._count, self._bits, self._sel = 0, [], False
        elif scl and pscl and not psda and sda:            # STOP
            self.stops += 1
        elif scl and not pscl:                             # rising SCL: sample
            if self._count < 8:
                self._bits.append(sda)
            self._count += 1
        elif not scl and pscl:                             # falling SCL: drive or release ACK
            if self._count == 8:
                byte = int("".join(map(str, self._bits)), 2)
                self.bytes.append(byte)
                self._bits = []
                if len(self.bytes) == 1 or not self._sel:
                    self._sel = (byte >> 1) == self.addr
                self._ack = self._sel
            elif self._count == 9:
                self._ack = False
                self._count = 0
        self._prev = (sda, scl)
