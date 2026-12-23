# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""docs/images/hunt_run.png and docs/site/hunt.json: one real hunt on the chip's Verilog, every run recorded from
outside by the device itself. Needs blind/build.sh. The device never sends the byte 13 (hunt/README.md)."""
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "..", "hunt"), os.path.join(HERE, "..", "..", "sdk")]
import test_twin as T  # noqa: E402
from units import Meter, MeterEatsReturn  # noqa: E402

said = []                                           # [ms, commands] of every run, first letters, seen by the device


class Watched(MeterEatsReturn):
    def answer(self, sent, nread=None):
        if said:
            said[-1][1] += chr(sent[0])
        return super().answer(sent)


t, dev, a, b, unit, _ = T.uart_pair(Watched(), Meter())
change = unit.change


def spy(now, lv, old):
    if (lv & ~old) >> T.RESET & 1:
        said.append([round(now / 60e3, 1), ""])
    change(now, lv, old)


unit.change = spy
h = T.TwinHunter(dev, a, b, trigger=T.TRIGGER, **T.UART_KINDS)
found = T.until_found(t, h, 100_000_000) / 60e3
r = h.report()
steps = [a.show(s) for s in r["steps"]]
said = [x for x in said if x[0] <= found]
runs = [(x, len(s)) for x, s in said]
print(f"{found:.0f} ms, {r['cases']} cases, {r['runs']} runs, {len(steps)} steps: {steps}")
print([(round(x, 1), n) for x, n in runs][:12], "...", [(round(x, 1), n) for x, n in runs][-8:])

with open(os.path.join(HERE, "..", "site", "hunt.json"), "w") as f:
    json.dump(dict(ms=round(found), runs=said, final="".join(chr(s[0]) for s in steps)), f, separators=(",", ":"))

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "text.color": "#111", "axes.labelcolor": "#333",
                     "xtick.color": "#555", "ytick.color": "#555"})
fig, ax = plt.subplots(figsize=(8, 3.3), dpi=200)
ax.scatter([x for x, _ in runs], [n for _, n in runs], s=9, color="#111", linewidths=0)
ax.set(xlabel="chip time, ms", ylabel="steps in the run", ylim=(0, 30), xlim=(0, found * 1.02))
ax.set_yticks([0, 7, 14, 21, 28])
ax.grid(axis="y", color="#e6e6e6", linewidth=0.8)
ax.set_axisbelow(True)
for s in ("top", "right", "left"):
    ax.spines[s].set_visible(False)
ax.spines["bottom"].set_color("#bbb")
ax.tick_params(length=0)
fig.tight_layout()
fig.savefig(os.path.join(HERE, "..", "images", "hunt_run.png"))
