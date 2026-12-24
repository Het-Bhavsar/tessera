#!/usr/bin/env python3
"""One-piece open-top tray for the bare Vicharak Vaaman V0.3. Needs: pip install cadquery

Millimetres. Axes: origin = board's bottom left corner,
z = 0 = board's top surface. Print as modelled: rails on the bed, no supports.
The board drops onto four pegs and snaps under four clips.
Run: python case.py [output folder]
"""
import sys
from pathlib import Path
import cadquery as cq

# --- board -------------------------------------------------------------------
BOARD = 85.0
BOARD_T = 1.64
BOARD_R = 3.5
HOLES = [(3.55, 71.5), (61.55, 71.5), (3.55, 22.5), (61.55, 22.5)]  # from the standoffs in the STEP file

# --- case --------------------------------------------------------------------
UNDER = 12.0         # free height below the board: raise it for a tall underside heatsink
GAP = 0.4            # board edge to wall, each side
WALL = 2.0
FLOOR = 2.4
CURB = 3.0           # what remains of the wall under the right-side ports

FOOT_H = 4.0         # rails under the floor; full length so the floor prints as short bridges
RAIL_W = 3.0
RAILS = [-2.4, 10.8, 27.2, 43.6, 60.0, 76.0, 84.4]   # left edge of each

POST_D = 5.6         # standoffs
PEG_D = 2.1          # pegs in the board's M2.5 holes
PEG_H = 1.2          # above the board

CLIP_W = 7.0
CLIP_LIP = 0.7       # overlap on the board edge
CLIPS = [("front", 28.5), ("front", 70.5), ("back", 72.0), ("left", 76.0)]  # side, centre
SLIT = 1.0

# --- derived -----------------------------------------------------------------
FLOOR_TOP = -BOARD_T - UNDER
FLOOR_BOT = FLOOR_TOP - FLOOR
OUT = GAP + WALL
MID = BOARD / 2


def box(x0, y0, z0, x1, y1, z1):
    return cq.Workplane("XY").box(x1 - x0, y1 - y0, z1 - z0, centered=False).translate((x0, y0, z0))


def slab(grow, z0, z1):
    """Board outline grown by `grow`, from z0 to z1."""
    s = BOARD + 2 * grow
    return (cq.Workplane("XY").box(s, s, z1 - z0, centered=(True, True, False))
            .edges("|Z").fillet(BOARD_R + grow).translate((MID, MID, z0)))


def place(part, side, pos):
    """Move something drawn for the front wall at x = 0 to its side and position."""
    part = part.translate((pos if side == "front" else BOARD - pos, 0, 0))
    turn = {"front": 0, "back": 180, "left": -90}[side]
    return part.rotate((MID, MID, 0), (MID, MID, 1), turn)


def clip_hook():
    # 45 degree underside (prints without support) and lead-in on top; y = 0 is the board edge
    tip = CLIP_LIP
    under = -0.25                       # hook starts here at the wall
    z_tip = under + GAP + tip
    return (cq.Workplane("YZ")
            .polyline([(-OUT, under - 1), (-GAP, under - 1), (-GAP, under), (tip, z_tip),
                       (tip, z_tip + 0.4), (-GAP - 0.6, z_tip + 0.4 + tip + GAP + 0.6),
                       (-OUT, z_tip + 0.4 + tip + GAP + 0.6)])
            .close().extrude(CLIP_W / 2, both=True))


def tray():
    t = slab(OUT, FLOOR_BOT, 0).cut(slab(GAP, FLOOR_TOP, 1))

    far = BOARD + OUT + 1
    # right: all ports; plugs hang below the board edge
    t = t.cut(box(BOARD - 1, 1.0, FLOOR_TOP + CURB, far, 84.5, 5))
    # left: microSD and PCIe ribbon, both under the board, and a finger notch in the floor
    t = t.cut(box(-far, 26.5, FLOOR_TOP, 1, 69.0, 5))
    def notch(grow, z0, z1):
        return (cq.Workplane("XY").center(-OUT, 60.9).slot2D(26 + 2 * grow, 18 + 2 * grow)
                .extrude(z1 - z0).translate((0, 0, z0)))
    # feet: rails, corner pads, and a rim that carries the floor around the notch
    feet = notch(2, FLOOR_BOT - FOOT_H, FLOOR_BOT)
    for x in RAILS:
        feet = feet.union(box(x, -OUT, FLOOR_BOT - FOOT_H, x + RAIL_W, BOARD + OUT, FLOOR_BOT))
    for x in (-OUT, BOARD - 4):
        for y in (-OUT, BOARD - 4):
            feet = feet.union(box(x, y, FLOOR_BOT - FOOT_H, x + 4 + OUT, y + 4 + OUT, FLOOR_BOT))
    t = t.union(feet.intersect(slab(OUT, FLOOR_BOT - FOOT_H, FLOOR_BOT)))
    t = t.cut(notch(0, FLOOR_BOT - FOOT_H - 1, FLOOR_TOP + 1))
    # front: 12 V USB-C plug
    t = t.cut(box(3.4, -far, -5.0, 20.3, 1, 5))

    # vents: front and back walls, floor
    for x in (35, 45, 55):
        t = t.cut(box(x, -far, FLOOR_TOP + 1, x + 7, 1, -3))
    for x in (8, 18, 28, 38, 48, 58):
        t = t.cut(box(x, BOARD - 1, FLOOR_TOP + 1, x + 7, far, -3))
    vents = (cq.Workplane("XY").pushPoints([(x, 13.5 + 7 * i) for x in (27, 62) for i in range(9)])
             .slot2D(31, 4).extrude(FLOOR + 2).translate((0, 0, FLOOR_BOT - 1)))
    for x, y in HOLES:   # keep the floor solid around the standoffs
        vents = vents.cut(cq.Workplane("XY").center(x, y).circle(POST_D / 2 + 2.5)
                          .extrude(FLOOR + 4).translate((0, 0, FLOOR_BOT - 2)))
    t = t.cut(vents)

    # standoffs with a flared base, and pegs with a tapered tip
    for x, y in HOLES:
        at = cq.Workplane("XY").center(x, y)
        post = at.circle(POST_D / 2).extrude(UNDER)
        flare = at.circle(POST_D / 2 + 1.5).workplane(offset=1.5).circle(POST_D / 2).loft()
        peg = (at.circle(PEG_D / 2).extrude(UNDER + BOARD_T + PEG_H).faces(">Z").chamfer(0.5))
        t = t.union(post.union(flare).union(peg).translate((0, 0, FLOOR_TOP))
                    .intersect(slab(OUT, FLOOR_TOP, 5)))

    # clips: strips of the wall freed by two slits, with a hook on top
    for side, pos in CLIPS:
        for s in (-1, 1):
            x = s * (CLIP_W + SLIT) / 2
            t = t.cut(place(box(x - SLIT / 2, -far, FLOOR_TOP, x + SLIT / 2, -GAP + 0.01, 5), side, pos))
        t = t.union(place(clip_hook(), side, pos))
    return t


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent)
    out.mkdir(exist_ok=True)
    part = tray()
    s = part.val()
    assert s.isValid() and len(part.solids().vals()) == 1
    cq.exporters.export(part, str(out / "vaaman-tray.step"))
    cq.exporters.export(part, str(out / "vaaman-tray.stl"), tolerance=0.03, angularTolerance=0.15)
    bb = s.BoundingBox()
    print(f"{bb.xlen:.1f} x {bb.ylen:.1f} x {bb.zlen:.1f} mm, {part.solids().val().Volume()/1000:.1f} cm3")
