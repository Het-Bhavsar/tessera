# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Draw the README figures from waveforms recorded in RTL simulation (test/test_figures.py).

    cd test && make COCOTB_TEST_MODULES=test_figures
    python docs/figures/make_figures.py          # writes docs/images/*.png
"""

import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
OUT = os.path.join(HERE, "..", "images")
NS = 1e9 / 60e6                     # one clock at 60 MHz

INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"
TRACE, ACCENT = "#257de0", "#f47230"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": GRID,
                     "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
                     "figure.dpi": 150, "savefig.bbox": "tight", "savefig.pad_inches": 0.15})


def load(name):
    with open(os.path.join(DATA, name + ".json")) as f:
        return json.load(f)


def lane(ax, y, samples, label, color=TRACE, x0=0):
    xs = [x0 + i for i in range(len(samples) + 1)]
    ys = [y + 0.7 * v for v in samples] + [y + 0.7 * samples[-1]]
    ax.step(xs, ys, where="post", color=color, lw=1.6, solid_joinstyle="miter")
    ax.text(-4, y + 0.35, label, ha="right", va="center", color=INK, fontsize=10)


def finish(ax, n, title, sub):
    ax.set_xlim(0, n)
    ax.set_yticks([])
    for s in ("left", "right", "top"):
        ax.spines[s].set_visible(False)
    ticks = list(range(0, n, max(10, int(round(n / 6, -1)))))
    ax.set_xticks(ticks)
    ax.set_xticklabels([f"{t * NS / 1000:.2f}" for t in ticks])
    ax.set_xlabel("time (µs, 60 MHz clock)")
    ax.set_title(title, loc="left", color=INK, fontsize=12, fontweight="bold", pad=18)
    ax.text(0, 1.02, sub, transform=ax.transAxes, color=MUTED, fontsize=9)


def fig_protocols():
    u, s0, s3, i2 = load("uart"), load("spi_mode0"), load("spi_mode3"), load("i2c")
    fig, axes = plt.subplots(3, 1, figsize=(10, 6.4), gridspec_kw={"height_ratios": [1, 1.6, 1.6]})
    # UART
    ax = axes[0]
    tx, bit = u["tx"], u["bit"]
    lane(ax, 0, tx, "TX")
    start = next(i for i in range(1, len(tx)) if tx[i - 1] and not tx[i])
    for f, ch in enumerate(u["data"]):
        s = start + f * 11 * bit
        labels = ["S"] + [str((ord(ch) >> k) & 1) for k in range(8)] + ["P"]
        for k, lab in enumerate(labels):
            ax.text(s + (k + 0.5) * bit, 0.85, lab, ha="center", color=MUTED, fontsize=7)
        ax.text(s + 5 * bit, -0.35, f"'{ch}' = {ord(ch):#04x}", ha="center", color=INK, fontsize=9)
    ax.set_ylim(-0.6, 1.1)
    finish(ax, len(tx), "UART 8N1", f"3 Mbaud ({bit} clocks per bit): every edge on the bit grid, LSB first")
    # SPI modes 0 and 3
    ax = axes[1]
    for k, (d, name) in enumerate(((s0, "mode 0"), (s3, "mode 3"))):
        y = 2.2 * (1 - k)
        n = min(len(d["sck"]), len(d["mosi"]))
        lane(ax, y + 1.0, d["sck"][:n], f"SCK ({name})")
        lane(ax, y, d["mosi"][:n], "MOSI", color=ACCENT)
    ax.set_ylim(-0.3, 4.1)
    finish(ax, max(len(s0["sck"]), len(s3["sck"])), "SPI, 0xA5 in modes 0 and 3",
           "same byte, CPOL/CPHA chosen in firmware: mode 0 samples on rising SCK, mode 3 idles high")
    # I2C
    ax = axes[2]
    sda, scl = i2["sda"], i2["scl"]
    lane(ax, 1.0, scl, "SCL")
    lane(ax, 0, sda, "SDA", color=ACCENT)
    st = next(i for i in range(1, len(sda)) if scl[i] and sda[i - 1] and not sda[i])
    h = i2["half"]
    ax.text(st, 1.85, "START", color=INK, fontsize=8, ha="center")
    first_bit = st + 2 * h
    for b, (lab, val) in enumerate((("0x50 + W", 0xA0), ("data 0x5C", 0x5C))):
        x = first_bit + b * 9 * 2 * h
        ax.text(x + 8 * h, 1.85, lab, color=INK, fontsize=8, ha="center")
        ax.text(x + 16.5 * h, 1.85, "ACK", color=MUTED, fontsize=8, ha="center")
    stop = max(i for i in range(1, len(sda)) if scl[i] and not sda[i - 1] and sda[i])
    ax.text(stop, 1.85, "STOP", color=INK, fontsize=8, ha="center")
    ax.set_ylim(-0.3, 2.1)
    finish(ax, len(sda), "I²C write at 400 kHz, open drain",
           "target ACKs address 0x50 and the data byte; SCL edges sit on an exact 150-clock grid")
    fig.tight_layout(h_pad=2.2)
    fig.savefig(os.path.join(OUT, "protocols.png"))
    plt.close(fig)


def fig_line_codes():
    d = load("line_codes")
    names = [("nrz", "NRZ"), ("nrzi", "NRZI (USB)"), ("manchester", "Manchester (10BASE-T)"),
             ("diffman", "Differential Manchester"), ("bmc", "Biphase mark (S/PDIF)"),
             ("miller", "Miller"), ("nrzi+stuff", "NRZI + stuffing (USB)")]
    bits, bc = d["bits"], d["bit_clocks"]
    # Every run is identical up to the coder, so one start time fits all rows: NRZ's first
    # bit is a 1, so its first edge is where bit 0 begins.
    nrz = d["nrz"]
    t0 = next(i for i in range(1, len(nrz)) if nrz[i] != nrz[i - 1])
    pre = 2 * bc
    width = pre + bc * (len(bits) + 1) + bc
    fig, ax = plt.subplots(figsize=(10, 5.2))
    for row, (k, label) in enumerate(names):
        seg = d[k][t0 - pre:t0 - pre + width]
        lane(ax, (len(names) - 1 - row) * 1.25, seg, label, color=ACCENT if k == "nrzi+stuff" else TRACE)
    for i, b in enumerate(bits):
        x = pre + i * bc
        ax.text(x + bc / 2, len(names) * 1.25 - 0.2, str(b), ha="center", color=MUTED, fontsize=8)
        ax.axvline(x, color=GRID, lw=0.6, zorder=0)
    # the stuffed 0: after the sixth 1 of the run of seven (bits 7-13), so where bit 13 would start
    run_end = pre + 13 * bc
    ax.annotate("stuffed 0", xy=(run_end + bc / 2, 0.75), xytext=(run_end + 2.2 * bc, 0.95),
                fontsize=8, color=INK, arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.8))
    ax.set_ylim(-0.3, len(names) * 1.25 + 0.2)
    finish(ax, width, "Seven line codings from one RTL block",
           "the same 16 bits, 8 clocks per bit; only a 16-bit table changes. Last row adds bit "
           "stuffing (a 0 after six 1s)")
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "line_codes.png"))
    plt.close(fig)


def fig_can():
    d = load("can_arbitration")
    fig, ax = plt.subplots(figsize=(10, 2.8))
    lane(ax, 2.5, d["tx0"], "node A (0x65A)")
    lane(ax, 1.25, d["tx1"], "node B (0x659)")
    lane(ax, 0, d["bus"], "bus (wired-AND)", color=ACCENT)
    diff = next((i for i in range(len(d["tx0"])) if d["tx0"][i] != d["bus"][i]), None)
    if diff is not None:
        ax.annotate("A sends recessive, reads dominant:\nloses arbitration, releases the bus",
                    xy=(diff, 3.2), xytext=(diff + 40, 3.6), fontsize=8, color=INK,
                    arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.8))
    ax.set_ylim(-0.3, 4.3)
    finish(ax, len(d["bus"]), "CAN-style bitwise arbitration between two engines",
           "both start on one event; the lower identifier wins bit-exactly (program can/arbitrate.tas)")
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "can_arbitration.png"))
    plt.close(fig)


def fig_timing():
    runs = [("single-cycle fetch", 45.0), ("+ instruction register", 50.6),
            ("+ pin sync, WAIT pre-decode", 53.0), ("+ one-hot decode, slew limit", 59.8),
            ("+ fetch mux, routing headroom", 62.9), ("+ host SPI v2 (FIFO status)", 53.1),
            ("+ jump flags as registers", 61.8), ("+ slew/cap repair margins", 62.8),
            ("+ 16-word RX FIFOs on all 3 engines", 57.8),
            ("+ reset + landing registers, RX 16/4/4, quad link", 63.7),
            ("+ flush, overflow flag", 62.1),
            ("+ data memory, engine links", 52.2), ("+ source field decoded early", 58.0),
            ("+ all operand fields decoded early (current)", 62.5)]
    fig, ax = plt.subplots(figsize=(8, 5.4))
    ys = range(len(runs))[::-1]
    for y, (name, mhz) in zip(ys, runs):
        ax.barh(y, mhz, height=0.55, color=TRACE)
        ax.text(mhz + 0.6, y, f"{mhz:.1f} MHz", va="center", color=INK, fontsize=9, zorder=5,
                bbox=dict(facecolor="white", edgecolor="none", pad=1))
    ax.axvline(60, color=ACCENT, lw=1.5)
    ax.text(60, len(runs) - 0.35, "60 MHz target", color=INK, fontsize=9, ha="center")
    ax.set_yticks(list(ys))
    ax.set_yticklabels([r[0] for r in runs])
    ax.set_xlim(0, 72)
    ax.set_xlabel("max clock at the slow corner (1.08 V, 125 °C), post-route STA")
    for s in ("right", "top"):
        ax.spines[s].set_visible(False)
    ax.grid(axis="x", color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    ax.set_title("Closing 60 MHz at every corner", loc="left", color=INK, fontweight="bold", pad=10)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "timing_closure.png"))
    plt.close(fig)


def fig_architecture():
    from matplotlib.patches import FancyBboxPatch
    fig, ax = plt.subplots(figsize=(10, 5.6))
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 56)
    ax.axis("off")

    def box(x, y, w, h, title, sub="", fill="#f3f6fb", edge=GRID, bold=True):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1.2",
                                    fc=fill, ec=edge, lw=1.0))
        ax.text(x + w / 2, y + h / 2 + (1.3 if sub else 0), title, ha="center", va="center",
                color=INK, fontsize=9.5, fontweight="bold" if bold else "normal")
        if sub:
            ax.text(x + w / 2, y + h / 2 - 1.8, sub, ha="center", va="center", color=MUTED, fontsize=7.5)

    def arrow(x0, y0, x1, y1, both=False):
        ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                    arrowprops=dict(arrowstyle="<|-|>" if both else "-|>", color=MUTED, lw=1.0,
                                    shrinkA=0, shrinkB=0, mutation_scale=9))

    # host side
    box(1, 40, 15, 9, "Host SPI", "Pico 2 / RP2350")
    box(1, 26, 15, 9, "Registers", "load, config, FIFOs")
    arrow(8.5, 40, 8.5, 35, both=True)
    # engines
    for i in range(3):
        y = 41 - i * 13
        ax.add_patch(FancyBboxPatch((22, y - 2), 50, 11, boxstyle="round,pad=0,rounding_size=1.2",
                                    fc="white", ec=TRACE, lw=1.2))
        ax.text(23.2, y + 7.6, f"engine {i}", color=TRACE, fontsize=8.5, fontweight="bold", va="center")
        box(23, y - 1, 11, 7, "SRAM", "256 × 32")
        box(35.5, y - 1, 11, 7, "core", "14 opcodes")
        box(48, y - 1, 11, 7, "line codec", "TX+RX table", fill="#fff4ec", edge=ACCENT)
        box(60.5, y - 1, 10.5, 7, "CRC", "1–32 bit", fill="#fff4ec", edge=ACCENT)
        arrow(16, 30.5, 22, y + 3.5)
    # shared
    box(22, 0.5, 24, 7, "timebase", "32-bit, absolute-time I/O")
    box(48, 0.5, 24, 7, "event fabric", "8 lines, cross-engine sync")
    # crossbar + pins
    box(77, 8, 10, 42, "pin\ncrossbar", "")
    ax.text(82, 12, "registered,\nopen drain,\nsync2 inputs", ha="center", va="center", color=MUTED, fontsize=7)
    for i in range(3):
        arrow(72, 41 - i * 13 + 3.5, 77, 41 - i * 13 + 3.5, both=True)
    for k, (lab, y) in enumerate((("8 in", 42), ("8 out", 29), ("8 bidir", 16))):
        if k == 0:
            arrow(93, y, 87, y)
        else:
            arrow(87, y, 93, y, both=(k == 2))
        ax.text(94, y, lab, va="center", color=INK, fontsize=8.5)
    ax.text(50, 54.5, "Tessera: three programmable engines, one shared clock and timebase",
            ha="center", color=INK, fontsize=11, fontweight="bold")
    ax.text(85, 3.5, "orange = table / parameter driven", ha="center", color=MUTED, fontsize=7.5)
    fig.savefig(os.path.join(OUT, "architecture.png"))
    plt.close(fig)



def _stuff_map(bits, n, mode):
    """Wire index of every data bit after stuffing (mode 0: 0 after n ones; 1: CAN)."""
    out, idx, run, last = [], 0, 0, None
    for b in bits:
        out.append(idx)
        idx += 1
        if mode == 0:
            run = run + 1 if b else 0
            if run == n:
                idx, run = idx + 1, 0
        else:
            run = run + 1 if b == last else 1
            last = b
            if run == n:
                idx, run, last = idx + 1, 1, 1 - b
    return out, idx


def _span(ax, x0, x1, y, text, color=MUTED):
    ax.annotate("", xy=(x0, y), xytext=(x1, y),
                arrowprops=dict(arrowstyle="<->", color=GRID, lw=0.8, shrinkA=0, shrinkB=0))
    ax.text((x0 + x1) / 2, y + 0.08, text, ha="center", va="bottom", color=color, fontsize=7.5)


def fig_more():
    import sys
    sys.path.insert(0, os.path.join(HERE, "..", "..", "sdk"))
    from tessera.decode import can_frame_bits, usb_packet_bits

    fig, axes = plt.subplots(4, 1, figsize=(10, 9.6), gridspec_kw={"height_ratios": [1.2, 1.5, 1.5, 1.5]})
    # ---- CAN frame ----
    ax = axes[0]
    d = load("can_frame")
    bus, bit = d["bus"], d["bit"]
    lane(ax, 0, bus, "CAN bus", color=ACCENT)
    sof = next(i for i in range(1, len(bus)) if bus[i - 1] and not bus[i])
    fb = can_frame_bits(0x123, bytes([0x11, 0x22]))
    m, nw = _stuff_map(fb, 5, 1)
    x = lambda k: sof + k * bit
    for a, b, t in ((0, 1, "SOF"), (1, 12, "ID 0x123"), (12, 19, "ctrl, DLC 2"), (19, 35, "data 11 22"),
                    (35, 50, "CRC-15")):
        _span(ax, x(m[a]), x(m[b - 1] + 1), 0.85, t)
    _span(ax, x(nw + 1), x(nw + 2), 0.85, "ACK", INK)
    ax.set_ylim(-0.3, 1.25)
    finish(ax, len(bus), "CAN 2.0A frame, 500 kbit/s, engine to engine",
           "engine 0 sends (CRC-15 from the CRC unit, stuff bits from the line coder); engine 1 "
           "receives and pulls the ACK slot low")
    # ---- USB ----
    ax = axes[1]
    d = load("usb_packet")
    dp, dm, bit, lead = d["dp"], d["dm"], d["bit"], d["lead"]
    lane(ax, 1.05, dp, "D+")
    lane(ax, 0, dm, "D-", color=ACCENT)
    pk = [0, 0, 0, 0, 0, 0, 0, 1] + usb_packet_bits(0xD, 0x15, 0xE)
    m, nw = _stuff_map(pk, 6, 0)
    x = lambda k: lead + k * bit
    for a, b, t in ((0, 8, "SYNC"), (8, 16, "PID SETUP"), (16, 23, "addr 0x15"), (23, 27, "endp 14"),
                    (27, 32, "CRC5")):
        _span(ax, x(m[a]), x(m[b - 1] + 1), 1.95, t)
    _span(ax, x(nw), x(nw + 2), 1.95, "EOP", INK)
    ax.set_ylim(-0.3, 2.35)
    finish(ax, len(dp), "USB full-speed SETUP token, 12 Mbit/s",
           "NRZI and bit stuffing from the line coder as a differential pair; CRC5 from the CRC unit; "
           "SE0 timed on the timebase")
    # ---- SWD, one column per SWCLK cycle (the host pauses between commands) ----
    ax = axes[2]
    d = load("swd_read")
    clk, dio, tg = d["swclk"], d["swdio"], d["target"]
    rises = [i for i in range(1, len(clk)) if clk[i] and not clk[i - 1]]
    bits = [dio[r - 1] for r in rises]                       # sampled just before each rising edge
    drv = [tg[r - 1] for r in rises]
    n = len(bits)
    ax.step(range(2 * n + 1), [1.05 + 0.7 * ((k % 2) == 1) for k in range(2 * n + 1)], where="post",
            color=TRACE, lw=1.4)
    ax.text(-0.8, 1.4, "SWCLK", ha="right", va="center", color=INK, fontsize=10)
    for k in range(n):
        c = ACCENT if drv[k] else TRACE
        y = 0.7 * bits[k]
        ax.plot([2 * k, 2 * k + 2], [y, y], color=c, lw=1.8, solid_capstyle="butt")
        if k + 1 < n and bits[k + 1] != bits[k]:
            ax.plot([2 * k + 2, 2 * k + 2], [y, 0.7 * bits[k + 1]], color=c, lw=1.8)
    ax.text(-0.8, 0.35, "SWDIO", ha="right", va="center", color=INK, fontsize=10)
    r0 = 2 * bits.index(1)                                  # start bit of the request
    _span(ax, r0, r0 + 16, 1.95, "request 0xA5")
    _span(ax, r0 + 18, r0 + 24, 1.95, "ACK OK", ACCENT)
    _span(ax, r0 + 24, r0 + 88, 1.95, "DPIDR = 0x2BA01477, LSB first", ACCENT)
    _span(ax, r0 + 88, r0 + 90, 1.95, "P", ACCENT)
    ax.set_ylim(-0.3, 2.35)
    ax.set_xlim(0, 2 * n)
    ax.set_yticks([])
    for sp in ("left", "right", "top"):
        ax.spines[sp].set_visible(False)
    ax.set_xticks(range(0, 2 * n + 1, 20))
    ax.set_xticklabels([str(t // 2) for t in range(0, 2 * n + 1, 20)])
    ax.set_xlabel("SWCLK cycle (3 MHz; idle time between host commands removed)")
    ax.set_title("SWD read of DPIDR (Arm debug port)", loc="left", color=INK, fontsize=12,
                 fontweight="bold", pad=18)
    ax.text(0, 1.02, "blue: the chip drives SWDIO, orange: the target model drives it; the wire is "
            "released at each turnaround (0 clocks of contention)", transform=ax.transAxes,
            color=MUTED, fontsize=9)
    # ---- I2C stretching ----
    ax = axes[3]
    d = load("i2c_stretch")
    scl, sda, held = d["scl"], d["sda"], d["target_scl"]
    lane(ax, 0, sda, "SDA", color=TRACE)
    lane(ax, 1.05, scl, "SCL")
    k = 0
    while k < len(held):
        if held[k]:
            j = k
            while j < len(held) and held[j]:
                j += 1
            ax.plot([k, j], [1.05, 1.05], color=ACCENT, lw=3.2, solid_capstyle="butt")
            _span(ax, k, j, 1.95, "target stretches SCL", ACCENT)
            k = j
        k += 1
    ax.set_ylim(-0.3, 2.35)
    finish(ax, len(scl), "I2C read at 400 kHz with clock stretching",
           "orange: the target holds SCL low; the engine waits, then re-times from the rising edge. "
           "Other long lows: the host is slow")
    fig.tight_layout(h_pad=1.6)
    fig.savefig(os.path.join(OUT, "more_protocols.png"))
    plt.close(fig)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    fig_protocols()
    fig_line_codes()
    fig_can()
    fig_timing()
    fig_architecture()
    fig_more()
    print("figures written to", os.path.normpath(OUT))
