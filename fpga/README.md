# Tessera on an FPGA

The chip does not exist yet, so the same Verilog runs on an FPGA board to show it working on real
pins. The board is a **Vicharak Vaaman** (Efinix Trion T120). A Raspberry Pi Pico 2 sits between the
PC and the board and speaks the chip's host link. Everything for the board is in [`vaaman/`](vaaman/).

Only one thing differs from the chip: the program memories are FPGA block RAM instead of the chip's
SRAM blocks. Processors, line coder, CRC unit, clock counter and host link are the same files as in `src/`.

## Where it stands (1 Jan 2027)

| What | Result | Evidence |
|---|---|---|
| Runs on the board at 60 MHz, the chip's own clock | **yes**, since 21 Dec | [bring-up at 60 MHz](vaaman/bringup/reports/2026-12-21-60mhz.md): 12 of 12 checks (jumper checks not run) |
| Timing at 60 MHz in Efinity | passes on 10 of 10 placement seeds, 63.1 to 65.8 MHz (before: 0 of 10, 53.6 to 57.7 MHz) | [timing report](vaaman/efinity/timing-closure-60mhz.md) |
| Size on the T120 | 24,489 logic elements (21.8 %), 6 block RAMs | same report |
| Protocol demos on the pins, recorded with a logic analyzer | 13 of 13 at 60 MHz and at 48 MHz | [60 MHz capture report](vaaman/capture/reports/2026-12-21-60mhz/capture_report.md) |
| Reprogramming one processor while two keep running | passes at both speeds | same report, `live_reprogram` |
| Stress run | 30 minutes at 48 MHz: 1,332,577 words, 0 errors. 30 minutes at 60 MHz on the ISA v1 build: 1,738,292 words, 0 errors | [48 MHz](vaaman/bringup/reports/2026-12-21-48mhz-stress.md), [60 MHz](vaaman/bringup/reports/2026-12-31-60mhz-stress.md) |
| All three engines at full load | 30 minutes at 60 MHz: 18 billion bits per engine through coder, pad and decoder, with links, CRC and memory busy, 0 errors | [full-load report](vaaman/bringup/reports/2027-01-01-60mhz-fullload.md) |
| A real part: CP2102 USB-serial adapter | 15 of 15 at both speeds, up to 921,600 baud | [UART report](vaaman/parts/reports/2026-12-21-60mhz-uart/uart_report.md) |
| Real parts: two SN65HVD230 CAN transceivers | 22 of 22 at both speeds, frames up to 1 Mbit/s | [21 Dec](vaaman/parts/reports/2026-12-21-60mhz-can/can_report.md), current build [2 Jan](vaaman/parts/reports/2027-01-02-60mhz-can/can_report.md) |
| 13 more demos written on 22 Dec | 13 of 13 on the board at 60 MHz | [capture report](vaaman/capture/reports/2026-12-31-60mhz-more/capture_report.md) |
| A real computer pings the chip | 1,400 of 1,400 pings answered, also ARP and UDP echo; no host involved | [ping report](vaaman/parts/reports/2026-12-31-60mhz-ethernet/eth_ping_report.md) |

How 60 MHz was reached: on the FPGA the slowest paths all ended at the pin outputs. For the FPGA
build only (`TESSERA_FPGA`), that piece of logic is arranged differently: one shifter per data source
and pin settings decoded ahead of time. It does the same thing clock for clock. **The chip's Verilog
is not changed**: with `TESSERA_FPGA` off, the three touched files preprocess to exactly the text they
had before. The full test suite passes on both forms, and the every-clock comparison with the
reference model passes on the FPGA form.

Not run on the board: the four-lane host link.

## Tests, protocol by protocol

"Board" means run on the Vaaman. "Model" means the same script run on the Python model of the chip
with an emulated 24 MS/s analyzer (this runs in CI on every push).

| Protocol | Test | Model | Board |
|---|---|---|---|
| UART | `capture`: `uart_3M`, `uart_115200`; `parts/uart.py` with a CP2102 | pass | pass |
| SPI host, modes 0-3 | `capture`: `spi_mode0` ... `spi_mode3` | pass | pass |
| SPI both ways, host and device | [`parts/spi.py`](vaaman/parts/spi.py): four jumpers, both ends ours | pass | pass, modes 0 to 3, 1 Jan ([report](vaaman/parts/reports/2027-01-01-60mhz-spi/spi_report.md)) |
| SPI flash, USB, LIN, Modbus, DALI and DHT22, answering or received | [`parts/jumpers.py`](vaaman/parts/jumpers.py): jumpers, both ends ours | pass | pass, 1 Jan ([report](vaaman/parts/reports/2027-01-01-60mhz-jumpers/jumpers_report.md)) |
| JTAG, SWD, 1-Wire, Microwire, HDMI-CEC, Morse, USB-PD, S/PDIF, sending | [`capture/demos_wires.py`](vaaman/capture/demos_wires.py) | pass | pass, 1 Jan, no device on the wires ([report](vaaman/capture/reports/2027-01-01-60mhz-wires/capture_report.md)) |
| WS2812 | `capture`: `ws2812` | pass | pass |
| DMX512 | `capture`: `dmx512` (send); [`parts/loopback.py`](vaaman/parts/loopback.py) (receive, own sender) | pass | pass |
| NEC infrared | `capture`: `nec_ir` (send); `parts/loopback.py` (receive, own sender) | pass | pass |
| USB low speed (packets out) | `capture`: `usb_low_speed` | pass | pass |
| A line code defined in the test | `capture`: `new_line_coding` | pass | pass |
| Three protocols at once | `capture`: `three_at_once` | pass | pass |
| Reprogramming while running | `capture`: `live_reprogram`; `bringup/stress.py` | pass | pass |
| CAN | `parts/can.py` with two transceivers | pass | pass |
| I2C | `capture`: `i2c_400k`; [`parts/i2c.py`](vaaman/parts/i2c.py): both ways with the Pico 2's own I2C block | pass | pass: Tessera as controller and as memory, 200 of 200 rounds each at 100 and 400 kHz ([report](vaaman/parts/reports/2026-12-22-60mhz-i2c/i2c_report.md)); 400 kHz on the analyzer, nobody answering ([report](vaaman/parts/reports/2026-12-22-60mhz-i2c/capture_report.md)) |
| Line codes from the atlas: FM0, Miller/MFM, biphase-mark, differential Manchester, pulse width, one with no name | `capture`: `line_fm0`, `line_miller`, `line_biphase_mark`, `line_diff_manchester`, `line_pwm_quarter`, `line_no_name_1537` | pass | pass, 31 Dec ([report](vaaman/capture/reports/2026-12-31-60mhz-more/capture_report.md)) |
| MIDI | `capture`: `midi` | pass | pass, 31 Dec ([report](vaaman/capture/reports/2026-12-31-60mhz-more/capture_report.md)) |
| LIN | `capture`: `lin_frame` (break length measured) | pass | pass, 31 Dec ([report](vaaman/capture/reports/2026-12-31-60mhz-more/capture_report.md)) |
| Modbus RTU | `capture`: `modbus_request` (CRC from the chip checked) | pass | pass, 31 Dec ([report](vaaman/capture/reports/2026-12-31-60mhz-more/capture_report.md)) |
| I2S | `capture`: `i2s` | pass | pass, 31 Dec ([report](vaaman/capture/reports/2026-12-31-60mhz-more/capture_report.md)) |
| MDIO | `capture`: `mdio_write` | pass | write passes, no PHY connected ([report](vaaman/parts/reports/2026-12-22-60mhz-i2c/capture_report.md)) |
| Wiegand | `capture`: `wiegand` | pass | pass, 31 Dec ([report](vaaman/capture/reports/2026-12-31-60mhz-more/capture_report.md)) |
| Naming an unknown line code, then receiving it | `capture`: `identify_fm0`; `parts/loopback.py`: ten codes | pass | pass, 31 Dec ([report](vaaman/capture/reports/2026-12-31-60mhz-more/capture_report.md)) |
| PS/2, SMBus | none yet: two open-drain wires, so a second pull-up | - | - |
| **USB mouse, plugged into a real computer** | [`parts/usb_mouse.py`](vaaman/parts/usb_mouse.py): the wiring and what to send back are at the top of the file | pass | **not run yet**: needs a bitstream of the ISA v1 design, a cut USB cable and 4 resistors |
| **Bug hunt** | [`parts/hunt.py`](vaaman/parts/hunt.py): two pull-up resistors, no other part; or the Pico 2 as the memory; or a real 24C02 | pass | pass without a part ([report](vaaman/parts/reports/2026-12-22-60mhz-i2c/hunt_report.md)); pass on the Pico 2, a separate device: 4 of 4 planted faults found and cut down, no false alarm ([report](vaaman/parts/reports/2026-12-22-60mhz-i2c/hunt_pico_report.md)); 24C02 not tried |
| **Two firmware versions compared** | [`parts/twin.py`](vaaman/parts/twin.py): two ESP32 boards with [`meter.ino`](vaaman/parts/meter/meter.ino), 7 wires | pass (Verilog) | **not run yet**. The sketch compiles in CI |
| **A wire nobody described** | [`parts/unknown_wire.py`](vaaman/parts/unknown_wire.py): two ESP32 boards with [`wire_device.ino`](vaaman/parts/wire_device/wire_device.ino), 8 wires. The chip finds the line code and the commands of a made-up device, speaks them and finds its bug | pass (Verilog, with the C++ of the sketch) | **not run yet**. The sketch compiles in CI |
| **10BASE-T, sending into a real network port** | [`parts/eth_send.py`](vaaman/parts/eth_send.py): an RJ45 jack with a transformer, 2 resistors, 1 capacitor | pass | pass: the link comes up, 200 of 200 frames right, 20 of 20 with a wrong checksum refused ([report](vaaman/parts/reports/2026-12-23-60mhz-ethernet/eth_send_report.md)) |
| **10BASE-T, receiving from a real network port** | [`parts/eth_recv.py`](vaaman/parts/eth_recv.py): the same jack and a MAX3485 module, 1 resistor | pass | 12,000 of 12,000 frames right; while also sending 11,949 of 12,000, then 25,000 of 25,000. The 51 bad ones came in one second and were all noticed; probably a touched wire ([report](vaaman/parts/reports/2026-12-23-60mhz-ethernet/eth_recv_report.md)). On 31 Dec 12,000 of 12,000 each way at once ([report](vaaman/parts/reports/2026-12-31-60mhz-ethernet/eth_recv_report.md)) |
| **10BASE-T, answering a computer's ping by itself** | [`parts/eth_ping.py`](vaaman/parts/eth_ping.py): wires as above | pass | pass, 31 Dec: ping, ARP, UDP echo ([report](vaaman/parts/reports/2026-12-31-60mhz-ethernet/eth_ping_report.md)) |
| USB full speed | none yet: a 24 MS/s analyzer cannot resolve it | - | - |

## Run it

```sh
# 1. Simulate the FPGA build (no board needed)
cd fpga/vaaman/sim && make

# 2. Every demo on the chip model (no board needed)
python3 fpga/vaaman/capture/run.py --model --mhz 60

# 3. On the board: bring-up first, then the demos, then the real parts
python3 fpga/vaaman/bringup/smoke.py --port /dev/ttyACM0 --mhz 60 --jumper
python3 fpga/vaaman/capture/run.py   --port /dev/ttyACM0 --mhz 60
python3 fpga/vaaman/capture/run.py   --port /dev/ttyACM0 --mhz 60 --only line_fm0 line_miller midi lin_frame modbus_request i2s wiegand
python3 fpga/vaaman/bringup/stress.py --port /dev/ttyACM0 --mhz 60
python3 fpga/vaaman/parts/usb_mouse.py --port /dev/ttyACM0 --mhz 60     # read its first lines before wiring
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
