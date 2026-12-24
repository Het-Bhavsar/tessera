# Printable tray for the Vaaman

One-piece, open-top tray for the bare Vicharak Vaaman V0.3: 89.8 x 89.8 x 23 mm, about 28 cm³ of plastic.
The board drops onto four pegs and snaps under four clips; no screws. Headers, jumpers, buttons and LEDs stay open,
and a HAT on the FPGA header can extend past the board edge.

| ![Tray with the board](assembled.png) | ![Empty tray](tray.png) |
|---|---|

- `case.py`: parametric source (CadQuery). `pip install cadquery`, then `python case.py` rewrites the two files below.
- `vaaman-tray.stl`, `vaaman-tray.step`: the result. Print rails down, without supports; designed for PLA.

**Status: draft, not sliced or printed yet.** Checked against Vicharak's STEP model of the board: no collisions, closest part 0.47 mm
away; assumed plug sizes clear every connector. Clip and peg strength and temperatures are not tested.

Before printing:

- Heatsinks are not in the model. There is about 10 mm between the RK3399 (underside) and the floor. For an underside heatsink
  taller than about 8 mm, raise `UNDER` in `case.py`.
- Remove any metal standoffs from the board's four mounting holes: the pegs go there.
