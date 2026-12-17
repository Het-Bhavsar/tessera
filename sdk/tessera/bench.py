# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""A model of the board around the chip: wires, pull-ups and the devices on them.

The same Bench runs beside the Python chip model (`attach_model`) and beside the Verilog in
cocotb (`test/tessera_host.py: run_bench`), so a protocol is checked against one model of
the far end at every evidence level.

Every clock the bench resolves each net it knows: a net is one or more chip pins tied together
plus the devices on it. Drivers are wired-AND (any 0 wins, as on an open-drain bus); a net
nobody drives takes its pull level (1 = pull-up, the default). Push-pull contention (two
drivers disagreeing on a net marked `push_pull`) is counted in `conflicts`.
Devices see the levels of the previous clock, like any real device with an input register.
"""

from collections import defaultdict

UO_FIRST, UO_LAST = 9, 15        # uo[1..7]: always driven by the chip (uo[0] is the host MISO)
UIO_FIRST = 16                   # uio[0..7]: driven when their output enable is set


class Device:
    """Base class: set self.drive[net] = 0 / 1 / None (released) in clock(levels)."""

    def __init__(self):
        self.drive = {}

    def clock(self, levels, now):
        pass


class Bench:
    def __init__(self):
        self.nets = {}            # name -> list of chip pins
        self.pull = {}            # name -> pull level
        self.push_pull = set()
        self.devices = []
        self.levels = {}
        self.trace = defaultdict(list)
        self.conflicts = 0
        self.now = 0

    def net(self, name, pins=(), pull=1, push_pull=False):
        """Declare a net: chip pins tied to it (any of ui 0-7, uo 9-15, uio 16-23)."""
        self.nets[name] = list(pins if isinstance(pins, (list, tuple)) else [pins])
        self.pull[name] = pull
        if push_pull:
            self.push_pull.add(name)
        self.levels[name] = pull
        return name

    def add(self, dev):
        self.devices.append(dev)
        return dev

    def step(self, out24, oe24, set_ui, set_uio):
        """One clock. out24/oe24: what the chip drives; set_ui(bit, v) / set_uio(bit, v)
        apply the resolved levels to the chip's inputs."""
        for name, pins in self.nets.items():
            vals = []
            for p in pins:
                if UO_FIRST <= p <= UO_LAST or (p >= UIO_FIRST and (oe24 >> p) & 1):
                    vals.append((out24 >> p) & 1)
            for d in self.devices:
                v = d.drive.get(name)
                if v is not None:
                    vals.append(v)
            if name in self.push_pull and len(set(vals)) > 1:
                self.conflicts += 1
            level = min(vals) if vals else self.pull[name]
            self.levels[name] = level
            self.trace[name].append(level)
            for p in pins:
                if p < 8:
                    set_ui(p, level)
                elif p >= UIO_FIRST:
                    set_uio(p - UIO_FIRST, level)
        for d in self.devices:
            d.clock(self.levels, self.now)
        self.now += 1


def attach_model(bench, model):
    """Run the bench beside the Python chip model, one step per clock."""
    def set_uio(b, v):
        model.uio_in = (model.uio_in & ~(1 << b)) | (v << b)

    def step(m):
        out24 = (m.uo_out << 8) | (m.uio_out << 16)
        oe24 = (0xFE << 8) | (m.uio_oe << 16)
        bench.step(out24, oe24, m.set_ui, set_uio)
    model.watch(step)
    return bench
