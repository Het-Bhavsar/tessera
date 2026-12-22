# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Read the pointer movements of the input device "Tessera" from the kernel and compare them with
the path in the chip's memory: two full squares with no step lost, doubled or changed."""
import re
import struct
import time

from writes import SQUARE

block = next(b for b in open("/proc/bus/input/devices").read().split("\n\n") if 'Name="Tessera"' in b)
event = re.search(r"event\d+", block).group()
steps, step, t0 = [], [0, 0], time.time()
size = struct.calcsize("llHHi")
with open(f"/dev/input/{event}", "rb", buffering=0) as f:
    while len(steps) < 2 * len(SQUARE):
        assert time.time() - t0 < 120, f"only {len(steps)} steps"
        data = f.read(size * 64)
        for k in range(0, len(data), size):
            _, _, kind, code, value = struct.unpack_from("llHHi", data, k)
            if kind == 2 and code < 2:                      # EV_REL, REL_X / REL_Y
                step[code] += value
            elif kind == 0 and code == 0:                   # SYN_REPORT
                steps.append(tuple(step))
                step = [0, 0]
want = [(x, y) for _, x, y in SQUARE]
start = next(k for k in range(len(want)) if (want * 4)[k:k + len(steps)] == steps)
print(f"{event}: {len(steps)} steps, the chip's square twice, from step {start}: exact")
