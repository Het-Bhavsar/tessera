# The board as it is wired right now

**What this file is:** the physical state of the bench, so it can be rebuilt after a teardown and so a
pin is never handed out twice. The pin plan in [README.md](README.md) says what each pin *can* be;
this file says what is *on* it today. Photographs are in [`wiring/`](../../wiring/); a photograph does
not say which resistor goes where, so this table is the record and the photographs illustrate it.

Keep it honest: when a wire moves, change this file in the same commit. A wrong entry here is worse
than no entry, because the next session will trust it.

## State on 2 Jan 2027

Bitstream `tessera_vaaman_60mhz_isa1_efdfd15_seed0.hex` (ISA v1, VERSION 6), 60 MHz, on the Vaaman.
Host: the Windows PC ("homemate"), Pico 2 on COM7, Saleae Logic on USB. 48 MHz fallback bitstream at
`/home/vicharak/tessera_vaaman_48mhz.hex`.

### Fitted and in use

| Pin | Signal | Goes to | Parts |
|---|---|---|---|
| 10 | `ui[0]` | Pico 2 GP10 | SCK |
| 7 | `ui[1]` | Pico 2 GP11 | CS_N |
| 8 | `ui[2]` | Pico 2 GP2 | MOSI lane 0 |
| 30 | `uo[0]` | Pico 2 GP6 | MISO lane 0 |
| 23 | `rst_n_pin` | Pico 2 GP20 | driven high by `tessera-bridge` 3.3 |
| 32 | `uio[4]` | HanRun HR911105A jack P3 | 47 Ω then 100 nF in series — Ethernet TD+ |
| 36 | `uio[5]` | CAN board A, CAN RX | **since 2 Jan 2027.** The Ethernet TD− wire (47 Ω to jack P6) is off; put it back for the Ethernet tests |
| 34 | `uio[7]` | CAN board A, CAN TX | SN65HVD230; 3.3 V on 40, GND on 38 |
| 35 | `uio[1]` | CAN board B, CAN RX | SN65HVD230; 3.3 V on 39, GND on 37 |
| 33 | `uio[2]` | CAN board B, CAN TX | CANH to CANH and CANL to CANL between the boards |
| 9 | `ui[4]` | MAX3485 RO | Ethernet receive. Jack P1–A, P2–B, 100 Ω across A/B; VCC 3.3 V, DE and RE to GND, DI open |
| 18 | `uo[7]` | CP2102 RXD | USB-serial adapter on COM6 |
| 29 | `ui[3]` | CP2102 TXD | **this is why the pin 5 jumper cannot go here** |
| 27 | ground | CP2102 GND | |
| 5 → 11 | `uo[1]` → `ui[5]` | jumper | **fitted 31 Dec 2026** on pin 11, not pin 29: the CP2102's TXD holds pin 29. Run with `--jumper-in 5` |
| 6 → 12 | `uo[2]` → `ui[6]` | jumper | **fitted 1 Jan 2027** for `parts/spi.py` (MOSI) |
| 24 → 14 | `uo[3]` → `ui[7]` | jumper | the same (SCK) |
| 13 → 25 | `uo[4]` → `uio[3]` | jumper | the same (MISO). **Take it off before `bringup/fullload.py`**, which drives both pins |
| 31 | `uio[0]` | 4.7 kΩ to 3.3 V (pin 39/40) | **fitted 31 Dec 2026** for `mdio_write` |

**The CP2102 is wired (31 Dec 2026, from the board).** This file listed only eight wires until
then and did not mention the adapter at all, which led to pin 29 being offered as free. All three of
its wires are on: RXD 18, TXD 29, GND 27.

**The jumper is fitted on pin 11, not pin 29** (31 Dec 2026): `smoke.py --jumper --jumper-in 5`
gives 15 of 15. The paragraph below is kept because it explains why pin 29 could not be used.

**The `uo[1]` pin 5 → `ui[3]` pin 29 jumper is NOT fitted** (checked 31 Dec 2026: `smoke.py
--jumper` times out on its first receive, and `smoke.py` without it is 12 of 12, which is the
no-jumper score). This file said it was fitted until then. Fit it for `identify_fm0` and for the
`--jumper` checks; take it off again for the UART test, which wants pin 29 for the CP2102 TXD.
**Or keep both:** `smoke.py --jumper-in N` and `run.py --jumper-in N` put the jumper on `ui[N]`
instead, so land it on a free input — `ui[5]` pin 11, `ui[6]` pin 12 or `ui[7]` pin 14 — and the
CP2102 can stay wired. The default is still 3, which is pin 29, as every report so far used.

The jack's other pins stay open. The transformer is inside the jack. A straight cable reaches the
Vaaman's own Linux port, which is the far end for both Ethernet tests.

**P2/P3 resistor short (29 Dec):** the resistors on the jack's P2 and P3 side were shorting. Found and
fixed by hand; half duplex then gave 12,000 of 12,000 frames. If receive suddenly fails wholesale,
check these two first.

**Receive polarity (29 Dec):** the rework swapped A and B, so the line is **no longer inverted**. Run
`eth_recv.py --not-inverted`. The script's default still matches the wiring described above
(`EthRx(inverted=True)`); the flag selects the reworked polarity. Symptom of getting it wrong: every
frame fails its checksum while all the damaged frames share a bit-identical 8-byte head.

### Free right now

`uo[5]` (15), `uo[6]` (16), `uio[6]` (17).

`ui[3]` (29) and `uo[7]` (18) are **not** free: the CP2102 is on them. `ui[5]` (11) now carries the
jumper and `uio[0]` (31) the MDIO pull-up and its clip.

**Analyzer channel numbering:** the ribbon is labelled 1-8, sigrok names the same wires D0-D7, so
wire N is D(N-1). Getting this wrong is what made `mdio_write` look like a chip fault on 31 Dec. Pins 15 and 16
carry no wire but do carry analyzer clips (`capture/wiring.json`); 5, 12 and 31 carry both.

`uo[7:4]` also drive the board's user LEDs, so they show activity. Ground: pins 21, 22, 27, 37, 38.
3.3 V: pins 39, 40.

## Pin conflicts between part tests

Two tests want the same pin; their wires cannot both be fitted.

| Pin | Wanted by | Note |
|---|---|---|
| 36 `uio[5]` | **Ethernet TD−** and **CAN module A** | CAN is fitted since 2 Jan, so the Ethernet tests cannot run until TD− is back |
| 34 `uio[7]` | CAN module A, `unknown_wire.py` reset | both only matter when CAN is fitted |
| 35 `uio[1]` | CAN module B, I2C SCL, USB mouse D+, `twin.py` reset | one at a time |
| 31 `uio[0]` | I2C SDA, MDIO, USB mouse D−, `twin.py` trigger | one at a time |
| 29 `ui[3]` | the loopback jumper, CP2102 TXD, `twin.py` board A | the jumper comes off for the UART test |

`unknown_wire.py` was chosen to avoid the UART, I2C and Ethernet pins, so its wires can stay fitted
alongside them. It does use pins 5 and 11, so **the loopback jumper comes off** for it.

**Before the USB mouse test:** take the 4.7 kΩ I2C pull-ups off `uio[0]` and `uio[1]` first. The FPGA's
weak pull-ups on `uio` would otherwise lift D+ against the computer's 15 kΩ pull-down.

## Pull-ups

The `uio` pull-ups are the FPGA's own weak ones: enough for a chip-internal open-drain bus at low
speed, not enough for a real bus. Fit 4.7 kΩ to 3.3 V for real I2C, 1-Wire, MDIO or a CAN transceiver.

Fitted today: 4.7 kΩ on `uio[0]` (pin 31) only. The I2C and MDIO work on 22 Dec used 4.7 kΩ on `uio[0]` and `uio[1]`; those came
off for the Ethernet wiring.

## Logic analyzer

Channel map lives in [`capture/wiring.json`](capture/wiring.json) and must match the clips.
**Measured on the board on 31 Dec 2026** — each pin driven high on its own by engine 0, and the
channel that followed it recorded — after six of the eight entries turned out to be wrong:

| Channel | Wire | Pin | | Channel | Wire | Pin |
|---|---|---|---|---|---|---|
| D0 | 1 | `uo[1]` (5) | | D4 | 5 | `uo[6]` (16) |
| D1 | 2 | `uo[2]`, clipped on pin 12, the far end of its jumper | | D5 | 6 | `uio[0]` (31) |
| D2 | 3 | **off since 1 Jan**; belongs on `uo[4]` (13 or 25) for `usb_low_speed` and `live_reprogram` | | D6 | 7 | **CANL** of the CAN boards since 2 Jan; on `uo[3]` (24) on 1 Jan |
| D3 | 4 | `uo[5]` (15) | | D7 | 8 | free |

The clips were most likely moved during the Ethernet rework of 29–30 Dec; only the map is
established, not the cause. What this file claimed before was D0 `uo[1]`, D1 `uo[2]`, D2 `uo[3]`,
D3 `uo[4]`, D4 `uo[5]`, D5 `uio[0]`, D6 `uio[1]`, D7 `uo[6]` — wrong from D2 on, which is why the
line-code demos, every one of which triggers on `uo[3]`, captured nothing.

**`uo[3]`, `uo[4]` and `uio[1]` have no clip today**, so they have no entry in `wiring.json` and `run.py` skips the demos
that need them. Wires 3 (D2) and 8 (D7) are free for them.

Analyzer ground to board ground. `demos_more.py` needs this map, plus 4.7 kΩ on `uio[0]` **and a
clip on it** for `mdio_write`, and the `uo[1]` jumper for `identify_fm0`. All are fitted as of
31 Dec 2026 (run with `--jumper-in 5`), and all thirteen demos passed on the board that day
([`capture/reports/2026-12-31-60mhz-more/`](capture/reports/2026-12-31-60mhz-more/capture_report.md)).
