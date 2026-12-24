# HAT for the Vaaman FPGA tests (v0.3, draft)

One board that replaces the loose wires of `../parts/*.py` and `../capture/`. It plugs onto the Vaaman's **outer**
40-pin header (J17), lies over the Vaaman and is screwed to its four mounting holes.

**Status: designed and checked on the computer only. Not ordered, not built, not tested. Do not order from it:** v0.4 will replace
the jumpers by switches that the Pico controls, so that the tests run without any rewiring.

![HAT on the Vaaman, simplified shapes](assembled.png)

![Placement, tracks and labels](board.png)

2 layers, 85 x 85 mm outline with cut-outs beside the Vaaman's USB and Ethernet jacks and at its voltage jumpers.
Schematic: [schematic.pdf](schematic.pdf) (drawn for v0.2; v0.3 has the same circuit, only the screw holes changed from M3 to M2.5).
EasyEDA Pro project: `easyeda/`.

**Mounting:** 8.5 mm high 2x20 socket on the underside, four 11 mm spacers, M2.5 screws. `printed/` has the spacers and a tray with
screw posts for M2.5 x 20 screws; neither has been printed. The hole positions were read off a picture (+-0.2 mm), so the HAT has 3.0 mm
holes. The heatsinks are on the Vaaman's underside (photo).

## What is on it

| Circuit | Used by | Chip pins |
|---|---|---|
| Socket for the Pico 2 bridge, reset button, jumpers for the 4-lane link | every test | `ui[2:0]`, `uo[0]`, `rst_n`; 4-lane also `ui[7:5]`, `uo[7:5]` |
| 2 x SN65HVD230 CAN, screw terminal | `parts/can.py` | `uio[7]`, `uio[5]`, `uio[2]`, `uio[1]` |
| 2 x MAX3485: RS-485 transceiver, and a line receiver for RS-485 or Ethernet | DMX512; `parts/eth_recv.py` | `uo[1]`, `ui[5]`, `uio[3]`; `ui[4]` |
| HR911105A Ethernet jack | `parts/eth_send.py`, `parts/eth_recv.py` | `uio[4]`, `uio[5]` |
| 24C02, 4.7 kOhm pull-ups | `parts/i2c.py`, `parts/hunt.py` | `uio[0]`, `uio[1]` |
| USB-B jack, low speed device | `parts/usb_mouse.py` | `uio[0]`, `uio[1]` |
| CP2102 header, loopback jumpers | `parts/uart.py`, `bringup/smoke.py --jumper` | `uo[7]`, `ui[3]`; `uo[1]`-`ui[3]`, `uo[2]`-`ui[4]` |
| Logic analyzer header, D4 and D6 selectable | `capture/run.py` | as in `capture/wiring.json` |
| SPI flash, IR LED and receiver, DS18B20, WS2812B-V6 | no test script yet | see the schematic |
| 2x16 expansion header, **3.3 V only**, ESD protected | anything else | all 20 protocol pins |

Tests share pins, so a jumper sits between each circuit and the chip. Fit only the jumpers of the test you run; the schematic
notes the conflicts. Every signal has a series resistor at the header. The header's 5 V pins are not connected.

## Checks

| Check | Result |
|---|---|
| EasyEDA schematic rules; schematic against board | 0 errors; 423 pins match |
| EasyEDA DRC | 0 violations |
| `tools/check_nets.py`: netlist against `pins.csv`, the wire lists of the parts tests and `capture/wiring.json` | 26 of 26 |
| `tools/exact_drc.py`: spacing and connections, exact geometry | smallest gap 0.187 mm |
| `tools/gerber_check.py`: Gerbers against JLCPCB's published 2-layer limits (read 24 Dec 2026) | all pass except one: the silkscreen outlines of D9 and SW1 (library parts) cross their own pads |
| `tools/placement.py`, `tools/assembly.py`: board, solder tails and parts against the boxes of Vicharak's STEP file | no collision, 2.1 mm clearance |

Known limits: 45 % of the track length has no ground on the other layer (36 % in v0.2, on a larger board); noise was not simulated or
measured. The HAT covers the RK3399 header, the JTAG header, the buttons and the DIP switches. Some small parts have no printed name.
The WS2812B-V6 runs at the bottom of its supply range (3.3 V).

## Rebuild

`tools/build.sh` runs the steps from the parts list (`circuit.py`) to Gerbers and checks. The steps were run one by one for this
version; the combined script has not been run from start to end. It needs EasyEDA Pro and the easyeda-eprj3 skill. The Gerbers
are not in the repository while this is a draft.
