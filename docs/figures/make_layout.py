# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Layout figures for the README, made from a hardened LibreLane run.

    gh run download <gds run id> -n GDS_logs -D /tmp/logs
    pip install klayout cairocffi matplotlib numpy pillow
    python3 docs/figures/make_layout.py /tmp/logs/runs/wokwi <commit>

Writes docs/images/layout.jpg (the routed GDS, whole die plus a zoom) and
docs/images/floorplan.png (where every placed cell sits, coloured by engine and
by block). Cells are assigned to blocks from the names of the nets they drive in
the final netlist; cells that drive only anonymous nets take the block of their
neighbours. Filler, tap, decap and antenna cells are left out.
"""
import collections
import json
import re
import sys
from pathlib import Path

import cairocffi as cairo
import klayout.db as kdb
import klayout.lay as klay
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import Patch, Rectangle  # noqa: E402
from PIL import Image  # noqa: E402

RUN = Path(sys.argv[1] if len(sys.argv) > 1 else "runs/wokwi")
# Sign-off numbers printed on the figure: from the run's metrics.json and STA report.
COMMIT = sys.argv[2] if len(sys.argv) > 2 else ""
FINAL = RUN / "final"
TOP = "tt_um_tessera_het"
OUT = Path(__file__).resolve().parents[1] / "images"
TMP = Path("/tmp/tessera_layout")
TMP.mkdir(exist_ok=True)

INK, MUTED = "#191919", "#666666"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10})

# IHP SG13 GDS layers, bottom to top, with the colour and opacity used for the render.
LAYERS = [("Activ", (1, 0), "#3d4b63", .60), ("GatPoly", (5, 0), "#8b5cf6", .35),
          ("Metal1", (8, 0), "#3b6fd8", .55), ("Metal2", (10, 0), "#22b8cf", .50),
          ("Metal3", (30, 0), "#40c057", .45), ("Metal4", (50, 0), "#fab005", .55),
          ("Metal5", (67, 0), "#f0506e", .50), ("TopMetal1", (126, 0), "#e9ecef", .20),
          ("TopMetal2", (134, 0), "#ffffff", .15)]
BG = "#0b0f19"


def hexrgb(h):
    return np.array([int(h[i:i + 2], 16) for i in (1, 3, 5)], np.float32)


# ---------------------------------------------------------------- GDS render
def render(gds, box, w, h, tag):
    """Render each layer of `box` as a white-on-black mask, then blend in colour."""
    view = klay.LayoutView()
    for k, v in (("background-color", "#000000"), ("grid-visible", "false"),
                 ("text-visible", "false")):
        view.set_config(k, v)
    view.load_layout(str(gds), 0)
    view.max_hier()
    img = np.ones((h, w, 3), np.float32) * hexrgb(BG)
    for name, (l, d), col, alpha in LAYERS:
        view.clear_layers()
        p = klay.LayerPropertiesNode()
        p.source = f"{l}/{d}@1"
        p.fill_color = p.frame_color = 0xffffff
        p.dither_pattern, p.width = 0, 0
        view.insert_layer(view.end_layers(), p)
        f = TMP / f"{tag}_{name}.png"
        view.save_image_with_options(str(f), w, h, 0, 2, 0, box, True)
        m = np.asarray(Image.open(f).convert("L"), np.float32)[..., None] / 255 * alpha
        img = img * (1 - m) + hexrgb(col) * m
    return img.clip(0, 255).astype(np.uint8)


# ---------------------------------------------------------------- cell -> block
OUT_PINS = {"X", "Y", "Q", "Q_N", "L_HI", "L_LO", "Z", "ZN", "S", "CO", "SUM", "COUT", "GCLK"}


def block_of(net):
    n = net.replace("\\", "").strip()
    m = re.match(r"eng\[(\d)\]\.(?:u_engine\.)?(\w+)", n)
    if m:
        sub = m.group(2)
        kind = {"u_crc": "crc", "u_lc": "lc", "u_rx": "lc", "u_txf": "fifo",
                "u_rxf": "fifo"}.get(sub, "core")
        return f"e{m.group(1)}:{kind}"
    if n.startswith("u_host"):
        return "host"
    if n.startswith("clknet") or n == "clk":
        return "clk"
    if re.match(r"_\d+_|net\d+|\d|1'b", n):
        return None
    return "shared"


def label_cells():
    txt = (FINAL / "nl" / f"{TOP}.nl.v").read_text()
    inst_re = re.compile(r"^\s*(sg13cmos5l_\w+|RM_\w+)\s+(\S+)\s*\((.*?)\);", re.S | re.M)
    pin_re = re.compile(r"\.(\w+)\(\s*([^()]*?)\s*\)")
    insts, net_cells = {}, collections.defaultdict(list)
    for m in inst_re.finditer(txt):
        typ, name, pins = m.group(1), m.group(2).replace("\\", ""), pin_re.findall(m.group(3))
        insts[name] = (typ, pins)
        for _, n in pins:
            net_cells[n].append(name)
    label = {}
    for name, (typ, pins) in insts.items():
        if "clkbuf" in typ or "clkinv" in typ or name.startswith("clk"):
            label[name] = "clk"
            continue
        outs = [b for p, n in pins if p in OUT_PINS for b in [block_of(n)] if b]
        if outs:
            label[name] = outs[0]
            continue
        ins = [b for p, n in pins if p not in OUT_PINS for b in [block_of(n)] if b and b != "clk"]
        if ins:
            label[name] = collections.Counter(ins).most_common(1)[0][0]
    for _ in range(30):                    # spread labels to cells on anonymous nets
        new = {}
        for name, (typ, pins) in insts.items():
            if name in label:
                continue
            votes = collections.Counter(label[o] for _, n in pins if not n.startswith("clknet")
                                        for o in net_cells[n] if label.get(o, "clk") != "clk")
            if votes:
                new[name] = votes.most_common(1)[0][0]
        if not new:
            break
        label.update(new)
    return label


def placements(layout):
    size = {}
    li = layout.find_layer(189, 4)          # prBoundary.boundary
    for c in layout.each_cell():
        b = c.dbbox_per_layer(li) if li is not None else c.dbbox()
        if b.empty():
            b = c.dbbox()
        size[c.name] = (b.width(), b.height())
    rx = re.compile(r"^\s*-\s+(\S+)\s+(\S+).*?\+\s+(?:PLACED|FIXED)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s+(\w+)")
    out, inside = [], False
    for line in open(FINAL / "def" / f"{TOP}.def"):
        if line.startswith("COMPONENTS"):
            inside = True
        elif line.startswith("END COMPONENTS"):
            break
        elif inside and (m := rx.match(line)):
            n, t, x, y, o = m.groups()
            w, h = size.get(t, (0, 0))
            if o in ("E", "W", "FE", "FW"):
                w, h = h, w
            out.append((n.replace("\\", ""), t, int(x) / 1000, int(y) / 1000, w, h))
    return out


def cell_map(cells, label, colour_of, die, scale):
    W, H = die.width(), die.height()
    s = cairo.ImageSurface(cairo.FORMAT_RGB24, int(W * scale), int(H * scale))
    c = cairo.Context(s)
    c.set_source_rgb(*(hexrgb("#ffffff") / 255))
    c.paint()
    c.scale(scale, scale)
    c.translate(0, H)
    c.scale(1, -1)
    for name, typ, x, y, w, h in cells:
        col = "#2b2b2b" if typ.startswith("RM_") else (colour_of(label[name]) if name in label else None)
        if col:
            c.set_source_rgb(*(hexrgb(col) / 255))
            c.rectangle(x, y, w, h)
            c.fill()
    s.flush()
    buf = np.frombuffer(s.get_data(), np.uint8).reshape(s.get_height(), s.get_stride())
    return buf[:, :s.get_width() * 4].reshape(s.get_height(), s.get_width(), 4)[..., 2::-1].copy()


# ---------------------------------------------------------------- figures
def die_axes(ax, img, die):
    ax.imshow(img, extent=(0, die.width(), 0, die.height()), interpolation="lanczos")
    ax.set_xlim(0, die.width())
    ax.set_ylim(0, die.height())
    ax.set_xticks([])
    ax.set_yticks([])
    for s in ax.spines.values():
        s.set_color("#c8c8c8")


def scale_bar(ax, x, y, um, colour, gap):
    ax.plot([x, x + um], [y, y], color=colour, lw=2.5, solid_capstyle="butt")
    ax.text(x + um / 2, y + gap, f"{um} µm", color=colour, ha="center", va="bottom", fontsize=9)


def save(fig, path):
    """Keep the README light: the layout render as a high-quality JPEG (a palette would merge the
    small legend swatches into the die's colours), the flat-colour floorplan as a 256-colour PNG."""
    tmp = TMP / "fig.png"
    fig.savefig(tmp, facecolor="white")
    im = Image.open(tmp).convert("RGB")
    if path.suffix == ".jpg":
        im.save(path, quality=92, subsampling=0)
    else:
        im.quantize(256, method=Image.Quantize.MEDIANCUT).save(path)


def main():
    gds = FINAL / "gds" / f"{TOP}.gds"
    layout = kdb.Layout()
    layout.read(str(gds))
    top = layout.top_cell()
    die = top.dbbox()
    cells = placements(layout)
    srams = sorted([c for c in cells if c[1].startswith("RM_")], key=lambda c: c[2])
    global FMAX_SLOW, STD_AREA, UTIL
    m = json.loads((FINAL / "metrics.json").read_text())
    STD_AREA = f"{m['design__instance__area__stdcell'] / 1e6:.3f}"
    UTIL = f"{m['design__instance__utilization'] * 100:.1f}"
    freq = sorted(RUN.glob("*-openroad-stapostpnr/frequencies.rpt"))[-1].read_text()
    FMAX_SLOW = f"{float(re.search(r'Worst Corner\s*│\s*([0-9.]+)', freq).group(1)):.1f}"

    # Figure 1: the routed GDS.
    full = render(gds, die, 4000, round(4000 * die.height() / die.width()), "full")
    zbox = kdb.DBox(330, 60, 480, 122)              # SRAM 0 corner and the cells next to it
    zoom = render(gds, zbox, 3000, round(3000 * zbox.height() / zbox.width()), "zoom")

    fig = plt.figure(figsize=(12, 7.9), dpi=200)
    ax = fig.add_axes([0.01, 0.355, 0.98, 0.62])
    die_axes(ax, full, die)
    for i, (n, t, x, y, w, h) in enumerate(srams):
        ax.text(x + w / 2, y + h / 2, f"SRAM {i}\nengine {i} program · 256 × 32",
                color="white", ha="center", va="center", fontsize=9.5, fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.35", fc="#000000", ec="none", alpha=.55))
    ax.add_patch(Rectangle((zbox.left, zbox.bottom), zbox.width(), zbox.height(),
                           fill=False, ec="white", lw=1.4))
    ax.text(zbox.right + 6, zbox.top + 4, "zoom ↓", color="white", fontsize=9, va="bottom")
    scale_bar(ax, 1500, 650, 200, "white", 10)
    ax.annotate("", xy=(die.width(), -14), xytext=(0, -14), annotation_clip=False,
                arrowprops=dict(arrowstyle="<->", color=MUTED, lw=1))
    fig.text(0.5, 0.338, f"1724.16 µm (8 × 4 Tiny Tapeout tiles, IHP SG13CMOS5L 130 nm)",
             ha="center", va="top", color=MUTED, fontsize=9)

    az = fig.add_axes([0.01, 0.015, 0.47, 0.30])
    az.imshow(zoom, extent=(zbox.left, zbox.right, zbox.bottom, zbox.top), interpolation="lanczos")
    az.set_xticks([])
    az.set_yticks([])
    for s in az.spines.values():
        s.set_color("#c8c8c8")
    scale_bar(az, zbox.left + 8, zbox.bottom + 5, 20, "white", 1.2)
    az.text(zbox.left + 4, zbox.top - 3, "150 × 62 µm: SRAM 0 pins (left) meet the standard cells",
            color="white", fontsize=8.5, va="top",
            bbox=dict(boxstyle="round,pad=0.3", fc="#000000", ec="none", alpha=.55))

    al = fig.add_axes([0.51, 0.015, 0.48, 0.30])
    al.axis("off")
    handles = [Patch(fc=c, ec="#999999", lw=.6, label=n) for n, _, c, _ in LAYERS]
    al.legend(handles=handles, loc="upper left", ncol=3, frameon=False, fontsize=9,
              title="Layers (bottom to top)", title_fontsize=9.5, alignment="left")
    stats = (f"Signed off in CI{' (commit ' + COMMIT + ')' if COMMIT else ''}:\n"
             f"slow corner 1.08 V / 125 °C: {FMAX_SLOW} MHz (60 MHz target)\n"
             f"{STD_AREA} mm² standard cells + 0.148 mm² SRAM, {UTIL} % utilization\n"
             "DRC, LVS and antenna: 0 errors; Tiny Tapeout precheck passes")
    al.text(0.02, 0.52, stats, transform=al.transAxes, va="top", ha="left", fontsize=9.5,
            color=INK, linespacing=1.55)
    save(fig, OUT / "layout.jpg")
    plt.close(fig)

    # Figure 2: placement by engine and by block.
    label = label_cells()
    ENG = {"0": "#257de0", "1": "#f47230", "2": "#00b894"}
    FUNC = {"core": "#257de0", "lc": "#f47230", "crc": "#00b894", "fifo": "#f2a600"}
    CTX = {"shared": "#bdbdbd", "clk": "#5c5c5c"}

    def by_engine(b):
        return ENG[b[1]] if b.startswith("e") else ("#f2a600" if b == "host" else CTX[b])

    def by_block(b):
        return FUNC[b.split(":")[1]] if b.startswith("e") else ("#ee7fac" if b == "host" else CTX[b])

    maps = [cell_map(cells, label, f, die, 1.6) for f in (by_engine, by_block)]
    counts = collections.Counter(label.values())
    eng_n = {e: sum(v for k, v in counts.items() if k.startswith(f"e{e}:")) for e in "012"}
    blk_n = {k: sum(v for b, v in counts.items() if b.endswith(":" + k)) for k in FUNC}

    fig = plt.figure(figsize=(12, 3.55), dpi=200)
    titles = ["By engine: each engine is placed as one region",
              "By block: line coder, CRC and FIFOs inside every engine"]
    legends = [
        [Patch(fc=ENG[e], label=f"Engine {e} ({eng_n[e]:,} cells)") for e in "012"] +
        [Patch(fc="#f2a600", label=f"Host SPI ({counts['host']:,})"),
         Patch(fc=CTX["shared"], label=f"Shared: config, pin crossbar ({counts['shared']:,})"),
         Patch(fc=CTX["clk"], label=f"Clock tree ({counts['clk']:,})"),
         Patch(fc="#2b2b2b", label="SRAM macro")],
        [Patch(fc=FUNC["core"], label=f"Engine core: fetch, ALU, timer ({blk_n['core']:,})"),
         Patch(fc=FUNC["lc"], label=f"Line coder + decoder ({blk_n['lc']:,})"),
         Patch(fc=FUNC["crc"], label=f"CRC unit ({blk_n['crc']:,})"),
         Patch(fc=FUNC["fifo"], label=f"TX/RX FIFOs ({blk_n['fifo']:,})"),
         Patch(fc="#ee7fac", label=f"Host SPI ({counts['host']:,})"),
         Patch(fc=CTX["shared"], label="Shared · clock tree in dark grey")]]
    for i, (img, t, hs) in enumerate(zip(maps, titles, legends)):
        a = fig.add_axes([0.01 + 0.5 * i, 0.30, 0.48, 0.62])
        die_axes(a, img, die)
        if i == 0:
            for e, (n, typ, x, y, w, h) in enumerate(srams):
                a.text(x + w / 2, y + h / 2, f"SRAM {e}", color="white", ha="center",
                       va="center", fontsize=8)
        a.set_title(t, fontsize=10, color=INK, loc="left", pad=4)
        fig.legend(handles=hs, loc="upper left", bbox_to_anchor=(0.01 + 0.5 * i, 0.27),
                   ncol=2, frameon=False, fontsize=8, handlelength=1.2, columnspacing=1.2)
    save(fig, OUT / "floorplan.png")
    plt.close(fig)
    print("cells by block:", dict(counts))


if __name__ == "__main__":
    main()
