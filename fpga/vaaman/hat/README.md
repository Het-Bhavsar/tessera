# HAT for the Vaaman FPGA tests (v0.4, draft)

One board that replaces the loose wires of `../parts/*.py` and `../capture/`. It plugs onto the Vaaman's **outer**
40-pin header (J17), lies over the Vaaman and is screwed to its four mounting holes. **No jumpers:** the Pico 2 switches
each circuit on and off.

**Status: designed and checked on the computer only. Not ordered, not built, not tested. Do not order from it yet:** the Pico firmware
that drives the switches and the command that runs all tests are not written, and the hole positions need measuring on a real board.

![HAT on the Vaaman, simplified shapes](assembled.png)

![Placement, tracks and labels; the ground fill is not drawn](board.png)

2 layers, 85 x 85 mm, inside the Vaaman's own outline, with cut-outs at its USB and Ethernet jacks and its voltage jumpers.
Schematic: [schematic.pdf](schematic.pdf). EasyEDA Pro project: `easyeda/`.

**Mounting:** 8.5 mm high 2x20 socket on the underside, four 11 mm spacers, M2.5 screws. `printed/` has the spacers and a tray with
screw posts for M2.5 x 20 screws; neither has been printed. The hole positions were read off a picture (+-0.2 mm), so the HAT has 3.0 mm
holes. The heatsinks are on the Vaaman's underside (photo).

![HAT, Vaaman and the tray from printed/, three sides and exploded; parts simplified](in-case.png)

## What is on it, and what switches it

A select is a Pico pin with a 10 kOhm pull-up: low = on. With the Pico off or in reset every circuit is off.

| Circuit | Select | Used by | Chip pins |
|---|---|---|---|
| Pico 2 bridge, 4-lane link, reset button | always connected | every test | `ui[2:0]`, `uo[0]`, `rst_n`; 4-lane also `ui[7:5]`, `uo[7:5]` |
| Serial port of the Pico (replaces the CP2102) | GP12, GP13 | `parts/uart.py` | `ui[3]`, `uo[7]` |
| Loopback | GP0 | `bringup/smoke.py --jumper` | `uo[1]`-`ui[3]`, `uo[2]`-`ui[4]` |
| 24C02 at address 0x57, 4.7 kOhm pull-ups, Pico as I2C memory | GP1 | `parts/i2c.py`, `parts/hunt.py` | `uio[0]`, `uio[1]` |
| USB-B jack, low speed device; its pull-up is switched too | GP14 | `parts/usb_mouse.py` | `uio[0]`, `uio[1]` |
| 2 x SN65HVD230 CAN on one pair | GP15 | `parts/can.py` | `uio[7]`, `uio[5]`, `uio[2]`, `uio[1]` |
| SPI flash W25Q128 | GP18 | no test script yet | `uo[4:2]`, `ui[6]` |
| Infrared LED and receiver | GP19 | no test script yet | `uo[1]`, `ui[7]` |
| 2 x MAX3485 RS-485: a transceiver and a second receiver | GP21 | DMX512, no test script yet | `uo[1]`, `ui[5]`, `uio[3]`; `ui[4]` |
| HR911105A Ethernet jack with a MAX3485 as line receiver | GP22 (receiver) | `parts/eth_send.py`, `parts/eth_recv.py` | `uio[4]`, `uio[5]`; `ui[4]` |
| DS18B20 thermometer, WS2812B-V6 LED | always connected | no test script yet | `uio[6]`; `uo[6]` |
| Logic analyzer header | D6 = `uio[1]`, or CANL while CAN is on | `capture/run.py` | as in `capture/wiring.json` |
| 2x16 expansion header at the front edge, **3.3 V only**, ESD protected | always connected | anything else | all 20 protocol pins |

The switches are three 74CBTLV3125 and one SN74LVC1G3157. I2C, USB and CAN share pins: only one may be on, and so may only one of
loopback, RS-485 and Ethernet receive (they share `ui[4]`). The future firmware has to enforce that; the board does not. GP28 measures the
Vaaman's 3.3 V so that the Pico can release its pins when the Vaaman is off. GP26 reads the RGB LED's data output.
Every signal has a series resistor at the header. The header's 5 V pins are not connected.

## Checks

| Check | Result |
|---|---|
| EasyEDA schematic rules; schematic against board | 0 errors, 0 warnings; 444 pins match |
| EasyEDA DRC | 0 violations |
| `tools/check_nets.py`: EasyEDA's netlist against `pins.csv`, the wire lists of the parts tests and `capture/wiring.json`, with the switches of each test closed; also looks for two outputs on one net | 45 of 45 |
| `tools/exact_drc.py`: spacing and connections, exact geometry | smallest gap 0.180 mm |
| `tools/gerber_check.py`: Gerbers against JLCPCB's published 2-layer limits (read 24 Dec 2026) | no limit broken except one: the silkscreen outlines of D9 and SW1 (library parts) cross their own pads. One gap, ground fill to a 3.3 V via, is 0.114 mm: above the limit of 0.10, below our target of 0.127 |
| `tools/placement.py`, `tools/assembly.py`: board, solder tails and parts against the boxes of Vicharak's STEP file | no collision, 2.1 mm clearance |

Known limits: 46 % of the track length has no ground on the other layer; noise was not simulated or measured. How much current the
Vaaman's 3.3 V header pins can supply is not documented. The HAT covers the RK3399 header, the JTAG header, the buttons and the DIP
switches. Some small parts have no printed name. The WS2812B-V6 runs at the bottom of its supply range (3.3 V).

## Rebuild

`tools/build.sh` runs the steps from the parts list (`circuit.py`) to Gerbers and checks. The steps were run one by one for this
version; the combined script has not been run from start to end. It needs EasyEDA Pro and the easyeda-eprj3 skill. EasyEDA can
report a "Netlist Error" that only comes from its page numbering; `channel.py` explains and removes it, and `build.sh` does not run it. The Gerbers
are not in the repository while this is a draft.
