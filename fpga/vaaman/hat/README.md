# HAT for the Vaaman FPGA tests (v0.2, draft)

One board that replaces the loose wires of `../parts/*.py` and `../capture/`. It plugs onto the Vaaman's **outer**
40-pin header (J17) and hangs outward past the board edge.

**Status: designed and checked on the computer only. Not ordered, not built, not tested. Do not order from it yet:** the socket
height, the heatsinks on the Vaaman and the package of the CAN and RS-485 chips are still to be confirmed.

![Board](board.png)

2 layers, 99.06 x 99.06 mm. Schematic: [schematic.pdf](schematic.pdf). EasyEDA Pro project: `easyeda/`.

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
| Schematic rules (EasyEDA), schematic against board | 0 errors; 423 pins match |
| `tools/check_nets.py`: netlist against `pins.csv`, the wire lists of the parts tests and `capture/wiring.json` | 26 of 26 |
| EasyEDA DRC | 0 violations |
| `tools/exact_drc.py`: spacing and connections, exact geometry | smallest gap 0.18 mm; every net connected |
| `tools/gerber_check.py`: Gerbers against JLCPCB's published 2-layer limits (read 24 Dec 2026) | all pass except one: the silkscreen outlines of D9 and SW1 (library parts) cross their own pads |
| `tools/check_vaaman.py`: position and height against Vicharak's STEP file, with an 8.5 mm socket | pins line up, 2.1 mm clearance |
| Collisions between the HAT's own parts in 3D | partial: only 22 parts have a 3D model |

Known limits: 36 % of the track length has no ground on the other layer (`uo[1]`, `uo[2]` and `uo[3]` about half); noise was not
simulated or measured. The HAT covers the Vaaman's JTAG header and needs supports under its outer end. The WS2812B-V6 runs at the
bottom of its supply range (3.3 V).

## Rebuild

`tools/build.sh` runs the steps from the parts list (`circuit.py`) to Gerbers and checks. The steps were run one by one for this
version; the combined script has not been run from start to end. It needs EasyEDA Pro and the easyeda-eprj3 skill. The Gerbers
are not in the repository while this is a draft.
