# SPDX-License-Identifier: Apache-2.0
"""Makes the two pictures of the chip that the explainer page shows, from a LibreLane run
(the GDS_logs artifact of the `gds` workflow):

    python3 docs/site/make_images.py RUN_DIR      # RUN_DIR holds final/gds, final/def, final/nl

    die.jpg      1600 px   the routed layout, every metal layer, as docs/images/layout.jpg draws it
    engines.jpg  1024 px   every placed cell, coloured by the processor it belongs to

Then run build.py. Needs klayout, cairocffi, numpy and Pillow (the same as make_layout.py).
The colours of the three processors here are the ones the page uses for them (template.html)."""
import sys
from pathlib import Path

import cairocffi as cairo
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "figures"))
import make_layout as ml          # reads RUN_DIR from sys.argv[1]

BG = "#0b0f19"                    # the render's empty silicon; also the page background
ENGINE = {"0": "#5b8cff", "1": "#ff5d7d", "2": "#e6ecf5"}
OTHER = "#4a5366"                 # shared logic, host port, clock tree
SRAM = "#161c2a"


def rgb(h):
    return [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def main():
    gds = ml.FINAL / "gds" / f"{ml.TOP}.gds"
    layout = ml.kdb.Layout()
    layout.read(str(gds))
    die = layout.top_cell().dbbox()
    w, h = 1600, round(1600 * die.height() / die.width())
    full = ml.render(gds, die, 4000, round(4000 * die.height() / die.width()), "full")
    Image.fromarray(full).resize((w, h), Image.LANCZOS).save(HERE / "die.jpg", quality=80)

    cells, label = ml.placements(layout), ml.label_cells()
    scale = 4.0                                     # draw large, then shrink: clean cell edges
    W, H = die.width(), die.height()
    s = cairo.ImageSurface(cairo.FORMAT_RGB24, int(W * scale), int(H * scale))
    c = cairo.Context(s)
    c.set_source_rgb(*rgb(BG))
    c.paint()
    c.scale(scale, scale)
    c.translate(0, H)
    c.scale(1, -1)
    for name, typ, x, y, cw, ch in cells:
        b = label.get(name)
        col = SRAM if typ.startswith("RM_") else None if b is None else ENGINE[b[1]] if b.startswith("e") else OTHER
        if col:
            c.set_source_rgb(*rgb(col))
            c.rectangle(x, y, cw, ch)
            c.fill()
    s.flush()
    buf = np.frombuffer(s.get_data(), np.uint8).reshape(s.get_height(), s.get_stride())
    img = buf[:, :s.get_width() * 4].reshape(s.get_height(), s.get_width(), 4)[..., 2::-1]
    Image.fromarray(img.copy()).resize((1024, round(1024 * H / W)), Image.LANCZOS).save(HERE / "engines.jpg", quality=88)
    n = {e: sum(1 for v in label.values() if v.startswith(f"e{e}:")) for e in "012"}
    print("cells per processor:", n, "| die.jpg", (w, h))


if __name__ == "__main__":
    main()
