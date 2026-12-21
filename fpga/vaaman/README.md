# Tessera on the Vicharak Vaaman FPGA

The same RTL as the chip, built for the Vaaman's **Efinix Trion T120F324**. With `TESSERA_FPGA`
defined, each engine's 256-word program memory becomes block RAM instead of the IHP SRAM macro;
engines, line coder and decoder, CRC unit, timebase and host SPI are the ASIC netlist's RTL, unchanged.

```
PC ──USB── Pico 2 (host/pico2-bridge) ──SPI 7.5 MHz + reset── Vaaman FPGA header ── protocol pins
                                                               └─ 10 MHz osc ─ PLL_BR2 ─ 60 MHz
```

## What is checked, and how far

| Check | Where | Status |
|---|---|---|
| The FPGA build (block RAM, Vaaman top level, reset synchronizer) runs the host protocol, every engine fetches across its whole RAM, UART loopback through the pins | `sim/` (cocotb + Icarus), CI `fpga` | pass |
| Synthesis for Trion: maps to LUT4/FF/adders and **6 × EFX_RAM_5K**; 15.3k LUT4 (13.7 % of the T120's 112,128 LEs), 4.1k FF, 2.2k adders (21 Dec, main d15e68f: RX FIFO 16 words on engine 0 and 4 on engines 1-2, quad host link, FPGA form of the jump conditions) | `synth/` (Yosys `synth_efinix`), CI `fpga` | pass |
| Bring-up script, run on the Python chip model (link, SPI, engines, internal loopback, jumper loopbacks) | `bringup/smoke.py --model --jumper`, CI `fpga` | pass |
| Efinity place and route, timing at 60 MHz, Interface Designer script, bitstream | `efinity/` | run 20 Dec 2026 on Windows on main 2f36246 (Efinity 2026.2.305.1.7, not in CI): interface script, synthesis, place and route and bitstream pass; 20,094 LEs (17.92 %), 6 block RAMs, PLL 60.000 MHz; **timing fails at 60 MHz**: setup slack −2.617 ns, Fmax 51.856 MHz (worst path engine 0 `ir_oh[3]` → engine 0 `x_ne_y`, 13 logic levels); hold +0.307 ns; best of the six P&R optimization levels is TIMING_3, Fmax 53.079 MHz (setup −2.173 ns). Report: [`efinity/timing-closure-2026-12-20.md`](efinity/timing-closure-2026-12-20.md). Since then (20 Dec): FPGA form of the jump conditions, thresholds decoded at write, waitt flag, P&R TIMING_3 + placer effort 5 in the project — **to be re-run in Efinity**; fallback `gen_interface.py --mhz 48` (period 20.8 ns, above today's 19.3 ns worst path; Ethernet needs 60) |
| On the board | `bringup/smoke.py --port …` | **not run yet** |

## Next on the board (21 Dec 2026)

The Efinity numbers above are from main 2f36246. Since then the RTL changed for FPGA timing (jump
conditions from the X/Y flops under `TESSERA_FPGA`, two more pre-computed flags) and for area (RX
FIFO 16/4/4 words instead of 16/16/16), and the project file now asks for `TIMING_3` and placer
effort 5. None of that has been through Efinity yet.

1. Pull main, run `python3 gen_interface.py` and compile in Efinity; note setup slack and Fmax in
   `efinity/` as before.
2. If 60 MHz closes: flash, wire the Pico 2 (bridge 3 wiring, `host/pico2-bridge/README.md`), run
   `bringup/smoke.py --port ... --jumper`, then `capture/run.py` with the logic analyzer.
3. If it does not: `python3 gen_interface.py --mhz 48`, compile, and run the same scripts with
   `--mhz 48`. Everything but 10BASE-T runs at 48 MHz (USB stays exact: 4 clocks per bit).
4. Quad host link on the board: `uo_out[5:7]` are on the user LEDs today; move them to three free
   header GPIOs in `pins.csv` first (TODO: choose them from Vicharak's pinout guide).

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

## Pin plan

Trion GPIO names are from Vicharak's [Vaaman pinout guide](https://docs.vicharak.in/_static/files/Vaaman0.3_Pinout_Guide_Rev0.3.pdf)
(FPGA 40-pin header) and their Efinity demos (clock `GPIOR_188` into `PLL_BR2`; user LEDs on
`GPIOT_RXN27`, `GPIOT_RXP27`, `GPIOT_RXP24`, `GPIOT_RXN24`). All 25 header GPIOs are used.
**Before wiring:** find each GPIO name's header pin number in the pinout guide, and set the bank
voltage jumpers (banks 1B, 1C, 2F) to **3.3 V**.

| Signal | Trion GPIO | Mode | Pull | Connects to |
|---|---|---|---|---|
| `clk_ref` | `GPIOR_188` | pll_clkin | none | board 10 MHz oscillator |
| `rst_n_pin` | `GPIOT_RXN29` | input | weak pullup | Pico 2 GP20 (optional) |
| `ui_in[0]` | `GPIOL_72` | input | none | Pico 2 GP10 SCK |
| `ui_in[1]` | `GPIOL_73` | input | none | Pico 2 GP11 CS_N |
| `ui_in[2]` | `GPIOL_75` | input | none | Pico 2 GP2 MOSI lane 0 |
| `ui_in[3]` | `GPIOR_168` | input | none | loopback from uo_out[1] |
| `ui_in[4]` | `GPIOR_173` | input | none | loopback from uo_out[2] |
| `ui_in[5]` | `GPIOR_174` | input | none | — |
| `ui_in[6]` | `GPIOR_178` | input | none | — |
| `ui_in[7]` | `GPIOR_183` | input | none | — |
| `uo_out[0]` | `GPIOR_187` | output | none | Pico 2 GP6 MISO lane 0 |
| `uo_out[1]` | `GPIOT_RXP28` | output | none | loopback to ui_in[3] |
| `uo_out[2]` | `GPIOT_RXN28` | output | none | loopback to ui_in[4] |
| `uo_out[3]` | `GPIOT_RXP29` | output | none | — |
| `uo_out[4]` | `GPIOT_RXN27` | output | none | user LED |
| `uo_out[5]` | `GPIOT_RXP27` | output | none | user LED |
| `uo_out[6]` | `GPIOT_RXP24` | output | none | user LED |
| `uo_out[7]` | `GPIOT_RXN24` | output | none | user LED |
| `uio[0]` | `GPIOL_17` | inout | weak pullup | — |
| `uio[1]` | `GPIOL_18` | inout | weak pullup | — |
| `uio[2]` | `GPIOL_20` | inout | weak pullup | — |
| `uio[3]` | `GPIOL_22` | inout | weak pullup | — |
| `uio[4]` | `GPIOL_24` | inout | weak pullup | — |
| `uio[5]` | `GPIOL_62` | inout | weak pullup | — |
| `uio[6]` | `GPIOL_63` | inout | weak pullup | — |
| `uio[7]` | `GPIOL_66` | inout | weak pullup | — |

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
FPGA has its own margin). Program the board as Vicharak's docs describe.

Without Efinity, everything else runs anywhere:

```
cd fpga/vaaman/sim && make                                   # FPGA build in simulation
cd fpga/vaaman/synth && yosys -q synth_efinix.ys && python3 check_fit.py
python3 fpga/vaaman/bringup/smoke.py --model --jumper        # the bring-up script, on the model
```

## Bring-up, in order

1. **Pico 2**: flash `tessera_bridge.uf2` (CI artifact of `pico2-bridge`, bridge 3). Wire GP10→ui[0] SCK,
   GP11→ui[1] CS_N, GP2→ui[2] MOSI, uo[0] MISO→GP6, GP20→rst_n_pin, GND↔GND
   (`host/pico2-bridge/README.md`). Quad host link: also GP3-5→ui[5:7] and uo[5:7]→GP7-9. On the
   Vaaman uo_out[5:7] go to user LEDs today: to use quad, move them to free header GPIOs in
   `pins.csv` / `efinity/gen_interface.py` (TODO: pick them from Vicharak's pinout guide).
2. `python3 fpga/vaaman/bringup/smoke.py --port /dev/ttyACM0` checks, and records in
   `bringup_report.md`:
   - link: bridge version, chip ID = `0x54455331`, VERSION = 3, CAPS = `0x10803`, status byte `xxxxxx01`;
   - SPI at 1, 2, 4, 6 and 7.5 MHz, 2,000 random write/read pairs each, keeps the fastest clean rate;
   - the chip clock against the PC clock (60 MHz ± 1 %);
   - every engine runs an echo program from block RAM;
   - UART at 3 Mbaud from uo[1] read back by another engine inside the chip.
3. Add a jumper **uo[1] (`GPIOT_RXP28`) → ui[3] (`GPIOR_168`)** and run with `--jumper`: UART at 1 and
   3 Mbaud and Manchester at 20 Mchip/s through the real pads.
4. Then the protocol demos: `python3 fpga/vaaman/capture/run.py --port /dev/ttyACM0 --la fx2lafw`
   records the pins with a logic analyzer (sigrok) and checks every capture with the SDK's
   independent decoders and device models: UART, SPI modes 0-3, I2C, WS2812, DMX512, NEC IR, USB
   low speed, a new line coding and three protocols at once. Wiring and options:
   [capture/README.md](capture/README.md). Real devices (CAN and RS-485 transceivers, 1-Wire DS18B20,
   SPI flash) come after that.

Commit each `bringup_report.md` with the date: it is the FPGA-level evidence the write-up cites.
