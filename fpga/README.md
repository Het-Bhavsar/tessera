# Tessera on an FPGA

The chip does not exist yet, so the same Verilog runs on an FPGA board to show it working on real
pins. The board is a **Vicharak Vaaman** (Efinix Trion T120). A Raspberry Pi Pico 2 sits between the
PC and the board and speaks the chip's host link. Everything for the board is in [`vaaman/`](vaaman/).

Only one thing differs from the chip: the program memories are FPGA block RAM instead of the chip's
SRAM blocks. Processors, line coder, CRC unit, clock counter and host link are the same files as in `src/`.

## Where it stands (22 Dec 2026)

| What | Result | Evidence |
|---|---|---|
| Runs on the board | yes, at 48 MHz | [bring-up report](vaaman/bringup/reports/2026-12-21-48mhz.md): 14 of 14 checks |
| 60 MHz on the board | **not yet.** 53.6 MHz with the committed settings; 57.7 MHz at best over ten placement seeds | [timing notes](vaaman/efinity/timing-closure-2026-12-21.md), [what is left](vaaman/README.md#what-is-left-on-the-board) |
| Protocol demos on the pins, recorded with a logic analyzer | 13 of 13 | [capture report](vaaman/capture/reports/2026-12-21-48mhz-bridge31/capture_report.md) |
| Reprogramming one processor while two keep running | 7 of 7 runs, nothing missing | same report, `live_reprogram` |
| 30-minute stress run | 41,647 rounds, 1,332,577 words, 0 errors | `vaaman/bringup/stress.py` |
| A real part: CP2102 USB-serial adapter | 15 of 15, up to 921,600 baud | [UART report](vaaman/parts/reports/2026-12-21-48mhz-uart/uart_report.md) |
| Real parts: two SN65HVD230 CAN transceivers | 22 of 22, frames up to 1 Mbit/s | [CAN report](vaaman/parts/reports/2026-12-21-48mhz-can/can_report.md) |
| 13 more demos written on 22 Dec | pass on the chip model at 48 and 60 MHz; **not yet run on the board** | [`vaaman/capture/demos_more.py`](vaaman/capture/demos_more.py) |

The chip itself is signed off at 60 MHz (62.1 MHz in the worst case). The FPGA's logic is slower than
the chip's, which is why the same design reaches less on the board. The 48 MHz build changes only the
clock: every program takes its timing from the clock rate it is given.

## Tests, protocol by protocol

"Board" means run on the Vaaman. "Model" means the same script run on the Python model of the chip
with an emulated 24 MS/s analyzer (this runs in CI on every push).

| Protocol | Test | Model | Board |
|---|---|---|---|
| UART | `capture`: `uart_3M`, `uart_115200`; `parts/uart.py` with a CP2102 | pass | pass |
| SPI host, modes 0-3 | `capture`: `spi_mode0` ... `spi_mode3` | pass | pass |
| WS2812 | `capture`: `ws2812` | pass | pass |
| DMX512 (send) | `capture`: `dmx512` | pass | pass |
| NEC infrared (send) | `capture`: `nec_ir` | pass | pass |
| USB low speed (packets out) | `capture`: `usb_low_speed` | pass | pass |
| A line code defined in the test | `capture`: `new_line_coding` | pass | pass |
| Three protocols at once | `capture`: `three_at_once` | pass | pass |
| Reprogramming while running | `capture`: `live_reprogram`; `bringup/stress.py` | pass | pass |
| CAN | `parts/can.py` with two transceivers | pass | pass |
| I2C | `capture`: `i2c_400k` | pass | not run: needs two 4.7 kOhm pull-ups |
| Line codes from the atlas: FM0, Miller/MFM, biphase-mark, differential Manchester, pulse width, one with no name | `capture`: `line_fm0`, `line_miller`, `line_biphase_mark`, `line_diff_manchester`, `line_pwm_quarter`, `line_no_name_1537` | pass | not run yet |
| MIDI | `capture`: `midi` | pass | not run yet |
| LIN | `capture`: `lin_frame` (break length measured) | pass | not run yet |
| Modbus RTU | `capture`: `modbus_request` (CRC from the chip checked) | pass | not run yet |
| I2S | `capture`: `i2s` | pass | not run yet |
| MDIO | `capture`: `mdio_write` | pass | not run yet: needs the I2C pull-up on `uio[0]` |
| Wiegand | `capture`: `wiegand` | pass | not run yet |
| Naming an unknown line code, then receiving it | `capture`: `identify_fm0` | pass | not run yet: needs a jumper `uo[1]` to `ui[3]` |
| SPI target, JTAG, SWD, PS/2, 1-Wire, DALI, SMBus, DHT22 | none yet: each needs a device on the far end | - | - |
| USB full speed, 10BASE-T | none yet: a 24 MS/s analyzer cannot resolve them, and 10BASE-T needs 60 MHz | - | - |

## Run it

```sh
# 1. Simulate the FPGA build (no board needed)
cd fpga/vaaman/sim && make

# 2. Every demo on the chip model (no board needed)
python3 fpga/vaaman/capture/run.py --model --mhz 48

# 3. On the board: bring-up first, then the demos, then the real parts
python3 fpga/vaaman/bringup/smoke.py --port /dev/ttyACM0 --mhz 48 --jumper
python3 fpga/vaaman/capture/run.py   --port /dev/ttyACM0 --mhz 48
python3 fpga/vaaman/capture/run.py   --port /dev/ttyACM0 --mhz 48 --only line_fm0 line_miller midi lin_frame modbus_request i2s wiegand
python3 fpga/vaaman/bringup/stress.py --port /dev/ttyACM0 --mhz 48
```

Building the bitstream, the pin plan and loading it are in [`vaaman/README.md`](vaaman/README.md).
The analyzer wiring and what each demo needs are in [`vaaman/capture/README.md`](vaaman/capture/README.md).

## Folders

| Folder | What is in it |
|---|---|
| `vaaman/rtl` | the FPGA top level and block-RAM program memory |
| `vaaman/efinity` | Efinity project, constraints, timing notes |
| `vaaman/sim` | simulation of the FPGA build |
| `vaaman/synth` | Yosys fit check (size on the T120) |
| `vaaman/bringup` | first checks on the board, and the stress run |
| `vaaman/capture` | protocol demos checked with a logic analyzer |
| `vaaman/parts` | tests with real parts on the pins |

## What a run should send back

The report file the script writes, the `.vcd` captures, a photo of the wiring, and the commit of main
the bitstream was built from.
