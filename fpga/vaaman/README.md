# Tessera on the Vicharak Vaaman FPGA

The same RTL as the chip, built for the Vaaman's **Efinix Trion T120F324**. With `TESSERA_FPGA`
defined, each engine's 256-word program memory becomes block RAM instead of the IHP SRAM macro;
engines, line coder and decoder, CRC unit, timebase and host SPI are the ASIC netlist's RTL, unchanged.

```
PC ──USB── Pico 2 (host/pico2-bridge) ──SPI 7.5 MHz + reset── Vaaman FPGA header ── protocol pins
                                                               └─ 10 MHz osc ─ PLL_BR2 ─ 60 MHz
```

## At the bench

- [WIRING.md](WIRING.md) — what is physically wired right now, free pins, pin clashes between tests
- [BENCH.md](BENCH.md) — symptoms that have cost time, and what caused them. Read before calling anything broken
- [to-test.md](../../docs/to-test.md) — the checklist: what has passed, what is left, and what each open test needs
- [parts/README.md](parts/README.md) — the real-part tests and what each needs
- [capture/README.md](capture/README.md) — the logic-analyzer demos

## What is checked, and how far

| Check | Where | Status |
|---|---|---|
| The FPGA build (block RAM, Vaaman top level, reset synchronizer) runs the host protocol, every engine fetches across its whole RAM, UART loopback through the pins | `sim/` (cocotb + Icarus), CI `fpga` | pass |
| Synthesis for Trion: maps to LUT4/FF/adders and **6 × EFX_RAM_5K**; 15.3k LUT4 (13.7 % of the T120's 112,128 LEs), 4.1k FF, 2.2k adders (21 Dec, main d15e68f: RX FIFO 16 words on engine 0 and 4 on engines 1-2, quad host link, FPGA form of the jump conditions) | `synth/` (Yosys `synth_efinix`), CI `fpga` | pass |
| Bring-up script, run on the Python chip model (link, SPI, engines, internal loopback, jumper loopbacks) | `bringup/smoke.py --model --jumper`, CI `fpga` | pass |
| Efinity place and route, timing at 60 MHz, Interface Designer script, bitstream | `efinity/` | run 21 Dec 2026 on Windows (Efinity 2026.2.305.1.7, not in CI): interface script, synthesis, place and route and bitstream pass. **60 MHz passes since commit 3cababf on ten of ten placement seeds**: setup slack +0.826 to +1.469 ns, Fmax 63.1 to 65.8 MHz; 24,489 LEs (21.84 %), 6 block RAMs ([report](efinity/timing-closure-60mhz.md)). Before it, main c773eff reached 53.588 MHz and the 48 MHz build (`gen_interface.py --mhz 48`) was used for bring-up. Older reports: [21 Dec](efinity/timing-closure-2026-12-21.md), [20 Dec, main 2f36246](efinity/timing-closure-2026-12-20.md) |
| On the board (level FPGA) | `bringup/smoke.py --port … --mhz 48 --jumper` | run 21 Dec 2026 on the 48 MHz build: **all 14 checks pass** ([report](bringup/reports/2026-12-21-48mhz.md)): link, SPI 1-6 MHz, clock, all three engines, UART at 1 and 3 Mbaud and Manchester at 16 Mchip/s through real pins. **60 MHz build (commit 3cababf, seed 4): 12 of 12** without the jumper, SPI up to 7.5 MHz ([report](bringup/reports/2026-12-21-60mhz.md)). Not run on the board: the quad link |
| Protocol demos on real pins (level FPGA) | `capture/run.py --port … --mhz 48` | run 21 Dec 2026, 48 MHz build, 24 MS/s analyzer: **13 of 13 pass** ([report](capture/reports/2026-12-21-48mhz-bridge31/capture_report.md); [first run](capture/reports/2026-12-21-48mhz/capture_report.md)), among them `live_reprogram`: engine 1 given four protocols in a row on the same pins (3-11 ms per reload over USB) while engines 0 and 2 kept transmitting with no count missing; `i2c_400k` not run (no pull-ups fitted). **60 MHz build: 13 of 13** ([report](capture/reports/2026-12-21-60mhz/capture_report.md)) |
| FIFO limits and stress on the board (level FPGA) | `bringup/stress.py --port … --mhz 48` | run 21 Dec 2026: TX and RX depths, dropped-word flag, flush pass on all three engines (12 of 12); then 30 minutes of random programs and data, one engine reprogrammed in each of 41,647 rounds: 1,332,577 words, 0 errors ([report](bringup/reports/2026-12-21-48mhz-stress.md)). 60 MHz build: 12 of 12, then 1 minute, 51,264 words, 0 errors ([report](bringup/reports/2026-12-21-60mhz-stress.md)). ISA v1 build at 60 MHz, 31 Dec: 12 of 12, then 30 minutes, 1,738,292 words, 0 errors ([report](bringup/reports/2026-12-31-60mhz-stress.md)) |
| Real part: CP2102 USB-serial adapter (level FPGA) | `parts/uart.py --port … --uart … --mhz 48 --la fx2lafw` | run 21 Dec 2026: **15 of 15** at 115200, 460800 and 921600 baud, each direction alone, then three engines at once (UART out, UART in, WS2812) ([report](parts/reports/2026-12-21-48mhz-uart/uart_report.md), with one open observation on the adapter side). 60 MHz build: 15 of 15 ([report](parts/reports/2026-12-21-60mhz-uart/uart_report.md)) |
| Real parts: two SN65HVD230 CAN transceivers (level FPGA) | `parts/can.py --port … --mhz 48 --la fx2lafw` | run 21 Dec 2026: **22 of 22**, CANL decoded independently, frames with ACK both ways up to 1 Mbit/s, arbitration with ACK up to 250 kbit/s ([report](parts/reports/2026-12-21-48mhz-can/can_report.md), with the limits found). 60 MHz build: 22 of 22 ([report](parts/reports/2026-12-21-60mhz-can/can_report.md)); ISA v1 build: 22 of 22 on 2 Jan ([report](parts/reports/2027-01-02-60mhz-can/can_report.md)) |

## What is left on the board

State on 21 Dec 2026: the 48 MHz build of main c773eff and the 60 MHz build of 3cababf run on the Vaaman. Bring-up passes 14 of 14 (48 MHz) and
13 demos pass on the pins, live reprogramming included (reports linked above). The Pico 2 firmware that drives `rst_n` high
works with the reset wire connected (60 of 60 demo runs). Open items, in the order that helps most:

| # | What | How | Who |
|---|---|---|---|
| 1 | The chip receiving on real pins: SPI data in, DMX512, IR, USB low speed, SPI target (UART and Manchester receive pass) | jumpers from outputs to inputs; scripts to be written | Krupal |
| 2 | I2C on real pins | 4.7 kOhm pull-ups to 3.3 V on `uio[0]` (SDA) and `uio[1]` (SCL), two analyzer channels in `capture/wiring.json`, a 24C02 at 0x50 if there is one; `capture/run.py --port ... --mhz 48 --only i2c_400k` | Krupal |
| 3 | Real devices on the pins, with photos. UART with the CP2102 and CAN over 2 x SN65HVD230 done 21 Dec. In hand: 2 x MAX3485 (DMX512 over RS-485), a second Pico 2 (I2C and SPI device, SWD target). Not in hand: 4.7 kOhm resistors, a WS2812 strip | power the modules from 3.3 V, never from header pins 1 and 3 (5 V); scripts to be written | Krupal |
| 4 | Quad host link on the board | `uo_out[5:7]` are on the user LEDs: move them to three free header GPIOs in `pins.csv` (TODO: choose them from Vicharak's pinout guide), rebuild, wire GP3-5 and GP7-9 | Krupal, after 1-3 |
| 5 | 10BASE-T on the board: sending into a real network port passes ([report](parts/reports/2026-12-23-60mhz-ethernet/eth_send_report.md)); receiving works through a MAX3485 module ([report](parts/reports/2026-12-23-60mhz-ethernet/eth_recv_report.md), with one unexplained second of bad frames); the ping station answers 1,400 of 1,400 ([report](parts/reports/2026-12-31-60mhz-ethernet/eth_ping_report.md)) | the wires of `parts/eth_recv.py` | sending, receiving and ping done |
| 6 | **Done 31 Dec, 13 of 13** ([report](capture/reports/2026-12-31-60mhz-more/capture_report.md)). Run the 13 demos added on 22 Dec on the board: six atlas line codes, MIDI, LIN, Modbus RTU, I2S, MDIO, Wiegand, `identify_fm0` (they pass on the model at 48 and 60 MHz) | `capture/run.py --port ... --mhz 60 --only line_fm0 line_miller line_biphase_mark line_diff_manchester line_pwm_quarter line_no_name_1537 midi lin_frame modbus_request i2s wiegand`; `mdio_write` after the pull-ups of item 2; `identify_fm0` with a jumper `uo[1]` to `ui[3]` | Krupal |
| 7 | Demos the capture kit does not have yet: SPI target, JTAG, SWD, PS/2, 1-Wire, DALI, SMBus, DHT22, USB full speed, 10BASE-T | each needs a device on the far end (the second Pico 2 can play it) or a faster analyzer; new entries in `capture/demos_more.py`, checked on the model first | open |

What to send back for each run: the report file the script writes, the `.vcd` captures, a photo of the
wiring, and the commit of main that the bitstream was built from.

## Files

| Path | What |
|---|---|
| `rtl/tessera_vaaman_top.v` | top level: chip + reset (async assert from pin or PLL unlock, 4-clock sync release) |
| `rtl/fpga_defines.v` | `` `define TESSERA_FPGA `` (first file in the project) |
| `pins.csv` | the pin plan: one row per signal, Trion GPIO resource, mode, pull |
| `efinity/tessera_vaaman.xml` | Efinity project (Trion T120F324, timing model C3), settings as in Vicharak's demos |
| `efinity/tessera_vaaman.sdc` | 60 MHz clock; asynchronous inputs (every input goes through the chip's synchronizer) |
| `efinity/gen_interface.py` | builds `tessera_vaaman.peri.xml` from `pins.csv` with Efinity's Python API |
| `sim/` | cocotb tests of the FPGA build |
| `synth/` | Yosys Trion synthesis + fit check |
| `bringup/smoke.py` | first-power-on checks; writes `bringup_report.md` |
| `parts/uart.py` | UART with a CP2102 adapter, alone and with all three engines busy; writes `uart_report.md` |
| `parts/can.py` | CAN over two SN65HVD230 transceivers: both directions with ACK, arbitration, CANL decoded from the analyzer; writes `can_report.md` |
| `bringup/fullload.py` | all three engines at once without a pause: line coder, links, CRC, data memory and pins, each engine checking itself; writes `fullload_report.md` |
| `bringup/stress.py` | FIFO limits, overflow flag, flush, then random programs and data for 30 minutes; writes `stress_report.md` |

## Pin plan

Trion GPIO names are from Vicharak's [Vaaman pinout guide](https://docs.vicharak.in/_static/files/Vaaman0.3_Pinout_Guide_Rev0.3.pdf)
(FPGA 40-pin header) and their Efinity demos (clock `GPIOR_188` into `PLL_BR2`; user LEDs on
`GPIOT_RXN27`, `GPIOT_RXP27`, `GPIOT_RXP24`, `GPIOT_RXN24`). All 25 header GPIOs are used.
Header pin numbers are from the same guide (board V0.3).
**Before wiring**, with the power off: set both bank voltage jumpers (VCCIO2F and VCCIO1B_1C) to **3.3 V**,
pins 1-2 of each 6-pin block (the default). The board has two 40-pin headers side by side: the FPGA's
is the **outer** one, at the board edge; the inner one belongs to the RK3399. Pins 1 and 3 carry 5 V.

| Signal | Trion GPIO | Header pin | Mode | Pull | Connects to |
|---|---|---|---|---|---|
| `clk_ref` | `GPIOR_188` | — (on board) | pll_clkin | none | board 10 MHz oscillator |
| `rst_n_pin` | `GPIOT_RXN29` | 23 | input | weak pullup | Pico 2 GP20 (optional, see Bring-up step 1) |
| `ui_in[0]` | `GPIOL_72` | 10 | input | none | Pico 2 GP10 SCK |
| `ui_in[1]` | `GPIOL_73` | 7 | input | none | Pico 2 GP11 CS_N |
| `ui_in[2]` | `GPIOL_75` | 8 | input | none | Pico 2 GP2 MOSI lane 0 |
| `ui_in[3]` | `GPIOR_168` | 29 | input | none | **wired**: loopback from uo_out[1] (the jumper) |
| `ui_in[4]` | `GPIOR_173` | 9 | input | none | *planned* loopback from uo_out[2], **never fitted**; today: Ethernet receive (MAX3485 RO) |
| `ui_in[5]` | `GPIOR_174` | 11 | input | none | — |
| `ui_in[6]` | `GPIOR_178` | 12 | input | none | — |
| `ui_in[7]` | `GPIOR_183` | 14 | input | none | — |
| `uo_out[0]` | `GPIOR_187` | 30 | output | none | Pico 2 GP6 MISO lane 0 |
| `uo_out[1]` | `GPIOT_RXP28` | 5 | output | none | **wired**: loopback to ui_in[3] (the jumper) |
| `uo_out[2]` | `GPIOT_RXN28` | 6 | output | none | *planned* loopback to ui_in[4], **never fitted**; free today |
| `uo_out[3]` | `GPIOT_RXP29` | 24 | output | none | — |
| `uo_out[4]` | `GPIOT_RXN27` | 13 | output | none | user LED |
| `uo_out[5]` | `GPIOT_RXP27` | 15 | output | none | user LED |
| `uo_out[6]` | `GPIOT_RXP24` | 16 | output | none | user LED |
| `uo_out[7]` | `GPIOT_RXN24` | 18 | output | none | user LED |
| `uio[0]` | `GPIOL_17` | 31 | inout | weak pullup | — |
| `uio[1]` | `GPIOL_18` | 35 | inout | weak pullup | — |
| `uio[2]` | `GPIOL_20` | 33 | inout | weak pullup | — |
| `uio[3]` | `GPIOL_22` | 25 | inout | weak pullup | — |
| `uio[4]` | `GPIOL_24` | 32 | inout | weak pullup | today: Ethernet TD+ |
| `uio[5]` | `GPIOL_62` | 36 | inout | weak pullup | today: Ethernet TD−. Also wanted by CAN module A: **conflict** |
| `uio[6]` | `GPIOL_63` | 17 | inout | weak pullup | — |
| `uio[7]` | `GPIOL_66` | 34 | inout | weak pullup | — |

**Planned versus wired.** This table is the pin *plan*: a note here does not mean a wire exists. Only
one loopback jumper is ever fitted, **uo[1] (pin 5) → ui[3] (pin 29)**; the uo[2] → ui[4] pair was
planned and never wired. What is physically on the board today, and which part tests clash over a pin,
is in [WIRING.md](WIRING.md). Before believing a wire exists, check there.

uo[7:4] sit on the header pins that also drive the board's user LEDs, so they show activity.
The uio pull-ups are the FPGA's weak pull-ups: enough for chip-internal open-drain buses at low speed;
put 4.7 kΩ on the board for real I2C, 1-Wire or CAN transceivers.

Clock: 10 MHz board oscillator × 96 / 16 = **60.000 MHz** (VCO 960 MHz; Vicharak's demos run the
same PLL at 800 and 1,600 MHz VCO). If Efinity rejects the setting, pick another M / output divider
for 60 MHz in the Interface Designer.

## Build

```
source <efinity>/bin/setup.sh
cd fpga/vaaman/efinity
python3 gen_interface.py                      # pins.csv -> tessera_vaaman.peri.xml
efx_run.py tessera_vaaman.xml --flow compile  # or open tessera_vaaman.xml in the Efinity IDE
```
Check the timing report for the 60 MHz `clk` (the ASIC meets 62.1 MHz at its worst corner; the
FPGA has its own margin: at least +0.826 ns on ten seeds, 21 Dec 2026). `gen_interface.py --mhz 48` makes a
48 MHz build with more margin.

### Loading the bitstream

The Vaaman's own Linux (RK3399) loads the FPGA; no JTAG cable is needed. Copy
`outflow/tessera_vaaman.hex` to the board and run there:

```
sudo vaaman-ctl -i tessera_vaaman.hex
```

The tool writes to the FPGA over `/dev/spidev0.0` and resets it through a GPIO, so reload after
every power cycle (confirmed 21 Dec 2026). The alternative is Efinity's programmer with a USB-to-JTAG
module on the 10-pin JTAG header.

### Console without a screen or Ethernet

A Pico 2 running Raspberry Pi's `debugprobe_on_pico2.uf2` works as the USB serial adapter
(1,500,000 baud, 8N1). Used 21 Dec 2026 to log in and join Wi-Fi; after that SSH is enough.

| RK3399 header (inner) | Pico 2 |
|---|---|
| 6 GND | pin 8 GND |
| 8 board TX | pin 7 GP5 |
| 10 board RX | pin 6 GP4 |

Pins 2 and 4, next to them, carry 5 V. Power the Vaaman first and plug the Pico in after it has booted;
unplug the Pico first when switching off. Press Enter to get the login prompt.
Power the Vaaman from a USB-C PD or QC supply that gives 12 V, never a plain 5 V one.

Without Efinity, everything else runs anywhere:

```
cd fpga/vaaman/sim && make                                   # FPGA build in simulation
cd fpga/vaaman/synth && yosys -q synth_efinix.ys && python3 check_fit.py
python3 fpga/vaaman/bringup/smoke.py --model --jumper        # the bring-up script, on the model
```

## Bring-up, in order

1. **Pico 2**: flash `tessera_bridge.uf2` (CI artifact of `pico2-bridge`, bridge 3.1; bridge 3 can misread bit 0, see `docs/verification.md`). Wire GP10→ui[0] SCK,
   GP11→ui[1] CS_N, GP2→ui[2] MOSI, uo[0] MISO→GP6, GND↔GND, and optionally GP20→rst_n_pin
   (`host/pico2-bridge/README.md`): FPGA header pins 10, 7, 8, 30, 19 and 23 in that order.
   **Leave GP20 off with bridge firmware built before 21 Dec 2026** (it also says `tessera-bridge 3`): it
   leaves GP20 undriven and the chip resets on every frame (the ID reads correctly, writes do not stick). Quad host link: also GP3-5→ui[5:7] and uo[5:7]→GP7-9. On the
   Vaaman uo_out[5:7] go to user LEDs today: to use quad, move them to free header GPIOs in
   `pins.csv` / `efinity/gen_interface.py` (TODO: pick them from Vicharak's pinout guide).
2. `python3 fpga/vaaman/bringup/smoke.py --port /dev/ttyACM0` (add `--mhz 48` for the 48 MHz build)
   checks, and records in
   `bringup_report.md`:
   - link: bridge version, chip ID = `0x54455331`, VERSION = 5, CAPS = `0x234803`, status byte `xxxxxx01`;
   - SPI at 1, 2, 4, 6 and 7.5 MHz, 2,000 random write/read pairs each, keeps the fastest clean rate;
   - the chip clock against the PC clock (60 MHz ± 1 %);
   - every engine runs an echo program from block RAM;
   - UART at 3 Mbaud from uo[1] read back by another engine inside the chip.

3. Add a jumper **uo[1] (`GPIOT_RXP28`, pin 5) → ui[3] (`GPIOR_168`, pin 29)** and run with `--jumper`: UART at 1 and
   3 Mbaud and Manchester at clk/3 (20 Mchip/s at 60 MHz, 16 at 48) through the real pads.
4. Then the protocol demos: `python3 fpga/vaaman/capture/run.py --port /dev/ttyACM0 --la fx2lafw`
   records the pins with a logic analyzer (sigrok) and checks every capture with the SDK's
   independent decoders and device models: UART, SPI modes 0-3, I2C, WS2812, DMX512, NEC IR, USB
   low speed, a new line coding and three protocols at once. Wiring and options:
   [capture/README.md](capture/README.md). Real devices (CAN and RS-485 transceivers, 1-Wire DS18B20,
   SPI flash) come after that.

Commit each `bringup_report.md` to `bringup/reports/` with the date: it is the FPGA-level evidence the write-up cites.
