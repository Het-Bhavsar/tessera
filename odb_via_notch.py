# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Tessera authors
#
# Square off tiny same-net notches between stacked via pads after detailed routing.
#
# Found 16-17 Dec 2026: where TritonRoute stacks a Via1 and a Via2 on one spot, their Metal2
# pads (and the router's min-area patches between them) can differ in width by 5 nm. The
# merged Metal2 polygon then has a 5 nm step, which KLayout's SG13CMOS5L deck flags as M2.b
# (Metal2 space/notch < 0.21 um) although the router sees no violation. The Tiny Tapeout
# precheck fails on it, and the same layout reproduces it on every run.
#
# For each signal net and each routing layer, this step looks at every pair of the net's own
# shapes on that layer (wire segments, via pads, patches) that touch or overlap, where one
# side of the pair is within `--max-step` of the other's on both edges (a sub-rule step, not
# a real jog), and both shapes are short (pads/patches, not long wires: `--max-short`). It adds the bounding rectangle of the pair to the net's own routing as a patch
# (DEF RECT, like the router's min-area patches). That only fills the notch: the new rectangle never extends past the outer edges of
# the two shapes by more than `--max-step`, and it is on the same net, so LVS is unchanged.
# KLayout DRC must still be run on the result (the Tiny Tapeout precheck does).
import collections

import click
import odb
from reader import click_odb


def rects_of_net(net, layer_names):
    """All rectangles of a net's regular routing on the given layers, in DBU
    (wire segments, router patches and the via pads on those layers)."""
    out = collections.defaultdict(list)
    wire = net.getWire()
    if wire is None:
        return out
    itr = odb.dbWirePathItr()
    itr.begin(wire)
    path = odb.dbWirePath()
    while itr.getNextPath(path):
        ps = odb.dbWirePathShape()
        while itr.getNextShape(ps):
            sh = ps.shape
            if sh.isVia():
                via = sh.getTechVia() or sh.getVia()
                if via is None:
                    continue
                vb = via.getBBox()
                ox, oy = sh.xMin() - vb.xMin(), sh.yMin() - vb.yMin()
                for b in via.getBoxes():
                    lay = b.getTechLayer()
                    if lay is not None and lay.getName() in layer_names:
                        out[lay.getName()].append(("via:" + via.getName(), (ox + b.xMin(), oy + b.yMin(), ox + b.xMax(), oy + b.yMax())))
            else:
                lay = sh.getTechLayer()
                if lay is not None and lay.getName() in layer_names:
                    out[lay.getName()].append(("seg", (sh.xMin(), sh.yMin(), sh.xMax(), sh.yMax())))
    return out


def notch_fill(a, b, step, short):
    """Bounding box of a and b if they touch and differ only by sub-rule steps, else None.
    Only short shapes (via pads, patches: at most `short` long in the stacking direction)
    qualify, so a long wire is never widened along its length."""
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    if ax0 > bx1 or bx0 > ax1 or ay0 > by1 or by0 > ay1:
        return None                                   # not touching
    u = (min(ax0, bx0), min(ay0, by0), max(ax1, bx1), max(ay1, by1))
    if u == a or u == b:
        return None                                   # one contains the other: no notch
    # stacked vertically (overlap in x): x edges must match to within `step`, on both sides
    x_close = abs(ax0 - bx0) <= step and abs(ax1 - bx1) <= step
    y_close = abs(ay0 - by0) <= step and abs(ay1 - by1) <= step
    if x_close and max(ay1 - ay0, by1 - by0) <= short:
        return u
    if y_close and max(ax1 - ax0, bx1 - bx0) <= short:
        return u
    return None


@click.command()
@click.option("--layers", default="Metal2,Metal3", help="Comma-separated routing layers to check")
@click.option("--max-step", "max_step_um", default=0.02, type=float, help="Largest edge offset (um) treated as a notch")
@click.option("--max-short", "short_um", default=0.6, type=float, help="Longest shape (um, along the stacking direction) that may be squared off")
@click_odb
def fix(reader, layers, max_step_um, short_um):
    block = reader.block
    tech = reader.tech
    dbu = block.getDefUnits()
    step = int(round(max_step_um * dbu))
    short = int(round(short_um * dbu))
    names = [n.strip() for n in layers.split(",") if n.strip()]
    tl = {n: tech.findLayer(n) for n in names}
    added = 0
    nets_touched = 0
    for net in block.getNets():
        if net.getSigType() in ("POWER", "GROUND"):
            continue
        rects = rects_of_net(net, set(names))
        fills = []
        for lname, items in rects.items():
            # Only the pattern that causes the notch: pads of two different via types (e.g. a
            # Via1 landing pad and a Via2 pad) of this net touching on this layer. Squaring off
            # wire segments or patches as well created new 5 nm slivers (tested 17 Dec 2026).
            pads = sorted(set((k, r) for k, r in items if k.startswith("via:")))
            all_rects = set(r for _, r in items)
            seen = set()
            for i in range(len(pads)):
                for j in range(i + 1, len(pads)):
                    (ki, ri), (kj, rj) = pads[i], pads[j]
                    if ki.split("_")[0] == kj.split("_")[0]:
                        continue                          # same via layer: not a stacked pair
                    u = notch_fill(ri, rj, step, short)
                    if u is None or u in seen or u in all_rects:
                        continue
                    seen.add(u)
                    fills.append((lname, u))
        if not fills:
            continue
        # keep only maximal fills (drop any contained in another fill on the same layer)
        keep = []
        for lname, r in fills:
            if not any(l2 == lname and (r2 != r) and r2[0] <= r[0] and r2[1] <= r[1] and r2[2] >= r[2] and r2[3] >= r[3]
                       for l2, r2 in fills):
                keep.append((lname, r))
        # Append each fill to the net's own routing as a patch (DEF "RECT"), like the router's
        # own min-area patches: special wires on signal nets are dropped by the DEF writer.
        enc = odb.dbWireEncoder()
        enc.append(net.getWire())
        for lname, (x0, y0, x1, y1) in keep:
            cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
            enc.newPath(tl[lname], "ROUTED")
            enc.addPoint(cx, cy)
            enc.addRect(x0 - cx, y0 - cy, x1 - cx, y1 - cy)
            added += 1
            print(f"[INFO] {net.getName()}: {lname} notch fill "
                  f"({x0 / dbu:.3f}, {y0 / dbu:.3f}) - ({x1 / dbu:.3f}, {y1 / dbu:.3f})")
        enc.end()
        nets_touched += 1
    print(f"[INFO] Notch fills added: {added} on {nets_touched} nets (layers {', '.join(names)}, max step {max_step_um} um)")


if __name__ == "__main__":
    fix()
