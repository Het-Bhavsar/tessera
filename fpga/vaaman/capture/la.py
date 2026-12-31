# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Logic-analyzer side of the hardware tests: capture pins, read the VCD back, put it on the
chip's clock grid (60 MHz unless told otherwise) so the SDK's independent decoders (tessera.decode, tessera.devices)
read a capture exactly as they read a simulation.

SigrokLA drives any sigrok-supported analyzer through sigrok-cli (fx2lafw 8-channel boards,
DSLogic, Saleae Logic, ...). ModelLA stands in for it on the Python chip model: it records the
pins every clock, then quantizes every edge to the analyzer's sample period with a random phase
and writes the same kind of VCD, so CI runs the whole capture -> parse -> decode path.
"""

import os
import random
import re
import shutil
import subprocess
import time

CLOCK_HZ = 60_000_000
_UNITS = {"s": 1.0, "ms": 1e-3, "us": 1e-6, "ns": 1e-9, "ps": 1e-12, "fs": 1e-15}


def read_vcd(path):
    """Returns ({signal name: [(time_s, value), ...]}, end_time_s). Scalar signals only."""
    scale, ids, trans, t = 1e-12, {}, {}, 0.0
    with open(path) as f:
        text = f.read()
    m = re.search(r"\$timescale\s+(\d+)\s*(\w+)\s+\$end", text)
    if m:
        scale = int(m.group(1)) * _UNITS[m.group(2)]
    for m in re.finditer(r"\$var\s+\w+\s+1\s+(\S+)\s+(\S+)(?:\s+\[\d+\])?\s+\$end", text):
        ids[m.group(1)] = m.group(2)
        trans[m.group(2)] = []
    body = text.split("$enddefinitions", 1)[1].split("$end", 1)[1]
    for tok in body.split():
        if tok[0] == "#":
            t = int(tok[1:]) * scale
        elif tok[0] in "01xXzZ" and tok[1:] in ids:
            v = 1 if tok[0] == "1" else 0 if tok[0] == "0" else None
            if v is not None:
                trans[ids[tok[1:]]].append((t, v))
    return trans, t


def to_clock_grid(transitions, end_s, clock_hz=CLOCK_HZ, start_s=0.0):
    """Sample a signal's transitions at every chip clock: list of 0/1, one per clock."""
    n = int((end_s - start_s) * clock_hz)
    out, level, k = [], transitions[0][1] if transitions else 0, 0
    for i in range(n):
        t = start_s + i / clock_hz
        while k < len(transitions) and transitions[k][0] <= t:
            level = transitions[k][1]
            k += 1
        out.append(level)
    return out


def edge_stats(transitions, unit_s):
    """Lengths of the intervals between edges, in units of unit_s (for timing checks)."""
    ts = [t for t, _ in transitions[1:]] if transitions and transitions[0][0] == 0 else \
        [t for t, _ in transitions]
    return [(b - a) / unit_s for a, b in zip(ts, ts[1:])]


class SigrokLA:
    """sigrok-cli capture. channels: {signal name: analyzer channel, e.g. "D0"}."""

    def __init__(self, driver="fx2lafw", rate_hz=24_000_000, conn=None, settle=0.25):
        if not shutil.which("sigrok-cli"):
            raise SystemExit("sigrok-cli not found: install sigrok (https://sigrok.org) or use --model")
        self.driver, self.rate, self.conn, self.settle = driver, rate_hz, conn, settle
        self.proc = None

    def arm(self, channels, seconds, path, trigger=None):
        """Start a capture of `seconds` into `path` (VCD). trigger: (analyzer channel, "r" | "f"
        | "e") or None; a tenth of the capture is kept from before the trigger, so the first edge
        is in it. Returns once sigrok-cli has had time to arm the device."""
        drv = self.driver + (f":conn={self.conn}" if self.conn else "")
        self.names = {ch: name for name, ch in channels.items()}
        # All channels are recorded: with a subset, sigrok's VCD (libsigrok 0.5.2) puts the lowest
        # channels' data under the names of the chosen ones (seen 21 Dec 2026).
        cmd = ["sigrok-cli", "--driver", drv, "--config", f"samplerate={self.rate}",
               "--samples", str(int(seconds * self.rate)),
               "--output-format", "vcd", "--output-file", path]
        if trigger:
            cmd[4] += ":captureratio=10"
            cmd += ["--triggers", f"{trigger[0]}={trigger[1]}", "--wait-trigger"]
        self.path, self.asked = path, seconds
        self.short = 0.0
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        # The analyzer needs a moment to arm, but not longer: a streaming USB analyzer waiting for
        # a trigger is sampling the whole time, and an FX2 board does not stream for ever. On the
        # bench PC (31 Dec 2026) it stopped after 0.2 s to 16 s, variable run to run, and a trigger
        # that arrives after it stopped gives an empty capture. Keep the wait short and let the
        # trigger do the waiting. See fpga/vaaman/BENCH.md.
        time.sleep(self.settle)
        if self.proc.poll() not in (None, 0):
            raise RuntimeError(f"sigrok-cli failed: {self.proc.stderr.read()}")

    def finish(self, timeout=30):
        _, err = self.proc.communicate(timeout=timeout)
        if self.proc.returncode:
            raise RuntimeError(f"sigrok-cli failed: {err}")
        if os.path.getsize(self.path) < 64:
            raise RuntimeError(
                "the analyzer did not deliver the capture: sigrok-cli recorded no samples at all, so "
                "the trigger never fired or the analyzer stopped streaming before it did. Check the "
                "pin really moves and that the channel is the one wiring.json names "
                "(fpga/vaaman/BENCH.md), and try a lower --rate")
        trans, end = read_vcd(self.path)
        # A USB analyzer that stops streaming early leaves a capture that parses but ends short.
        # Record how short: a protocol that is all inside it still decodes, so this is not an error
        # by itself, but it is the first thing to suspect when such a capture does not decode.
        self.short = 0.0 if end >= 0.95 * self.asked else end
        return {self.names[ch]: tr for ch, tr in trans.items() if ch in self.names}, end


class ModelLA:
    """The same interface on the Python chip model (see module docstring)."""

    def __init__(self, dev, rate_hz=24_000_000, seed=1, clock_hz=CLOCK_HZ):
        from tessera.sim import Recorder
        self.dev, self.rate, self.rng, self.clock_hz = dev, rate_hz, random.Random(seed), clock_hz
        self._Recorder = Recorder

    def arm(self, channels, seconds, path, trigger=None):
        self.pins, self.path, self.seconds = channels, path, seconds
        self.rec = self._Recorder(self.dev.model, channels)

    def finish(self, timeout=None):
        self.rec.stop()
        period, phase = 1 / self.rate, self.rng.random() / self.rate
        with open(self.path, "w") as f:
            f.write("$timescale 1 ps $end\n$scope module la $end\n")
            ids = {name: chr(33 + i) for i, name in enumerate(self.pins)}
            for name, i in ids.items():
                f.write(f"$var wire 1 {i} {name} $end\n")
            f.write("$upscope $end\n$enddefinitions $end\n")
            events = {}
            for name, s in self.rec.samples.items():
                prev = None
                for k, v in enumerate(s):
                    if v != prev:
                        t = k / self.clock_hz                                   # chip edge
                        q = phase + period * -(-(t - phase) // period)     # next LA sample
                        events.setdefault(round(max(q, 0) * 1e12), []).append(f"{v}{ids[name]}")
                        prev = v
            for t in sorted(events):
                f.write(f"#{t}\n" + "\n".join(events[t]) + "\n")
            n = max(len(s) for s in self.rec.samples.values())
            f.write(f"#{round(n / self.clock_hz * 1e12)}\n")
        return read_vcd(self.path)

    def wait_done(self, seconds):
        pass
