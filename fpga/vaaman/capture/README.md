# Protocol checks with a logic analyzer

`run.py` starts each protocol on the chip (Vaaman FPGA through the Pico 2 bridge), records the
pins with a logic analyzer through `sigrok-cli`, and checks the capture with the SDK's
**independent** decoders and device models (`tessera.decode`, `tessera.devices`, written from each
protocol's specification, never from Tessera's tables). Captures are put on the chip's
clock grid (`--mhz`, default 60) first, so the same checkers read a capture exactly as they read a simulation.

The same script runs in CI on the Python chip model with an emulated 24 MS/s analyzer (edges
quantized to the sample period with a random phase), so the capture → parse → decode path is
tested before the board exists.

## What you need

- The board brought up with `../bringup/smoke.py` first (link, SPI, clock, engines).
- A logic analyzer sigrok supports: an 8-channel 24 MS/s `fx2lafw` board is enough for every demo
  here. Install sigrok-cli (`apt install sigrok-cli` / sigrok.org) and check `sigrok-cli --scan`.
- Analyzer ground to board ground; channels as in `wiring.json` (edit it to match your wires).
  **Measure the map, do not assume it**: drive one pin high at a time and see which channel follows
  (the recipe is in [`../BENCH.md`](../BENCH.md)). A clip that is on nothing sits high and follows
  nothing, which reads like a stuck pin.
- An FX2 analyzer streams and does not stream for ever, so it is sampling the whole time it waits
  for its trigger. `--la-settle` (default 0.25 s) is how long it is given to arm before the
  protocol starts, `--slack` (default 0.25 s) how much capture follows the trigger, and
  `--retries` (default 2) how many times a capture the analyzer failed to deliver is re-taken.
  Shorten the first two and raise the last if captures come back empty or cut short.
- For `i2c_400k`: 4.7 kΩ pull-ups to 3.3 V on `uio[0]` (SDA) and `uio[1]` (SCL), and a target at
  `--i2c-addr` (default 0x50, e.g. a 24C02 EEPROM) to see ACKs; without one the check expects NACK.

## Run

```
pip install -e ../../../sdk pyserial
python run.py --port /dev/ttyACM0 --la fx2lafw            # all demos
python run.py --port /dev/ttyACM0 --la fx2lafw --only uart_3M spi_mode0 ws2812
python run.py --port /dev/ttyACM0 --la fx2lafw --mhz 48     # FPGA built for 48 MHz
python run.py --model                                      # no hardware (what CI runs)
```

Each run writes `captures/<demo>.vcd` (open in PulseView or GTKWave) and `capture_report.md`.
**Commit the report and the captures of a hardware run to `reports/`, with the date**: that is the FPGA-level
evidence the README and write-up cite. Then cross-check a few captures in PulseView with sigrok's
own decoders (UART, SPI, I2C, USB signalling, IR NEC, DMX512): a third decoder nobody on the
team wrote.

## Demos

| Demo | Pins | Check |
|---|---|---|
| `uart_3M`, `uart_115200` | `uo[1]` | 8N1 decode; at 3 Mbaud every edge inside a frame on the bit grid |
| `spi_mode0`…`spi_mode3` | `uo[2]` MOSI, `uo[3]` SCK | MOSI decoded on the mode's capture edge at 3.75 MHz (4 MHz with `--mhz 48`) |
| `i2c_400k` | `uio[0]` SDA, `uio[1]` SCL | START, address byte, ACKs on the wire match what the engine saw |
| `ws2812` | `uo[1]` | WS2812B timing model (datasheet windows ±150 ns) latches the 4 colours |
| `dmx512` | `uo[1]` | DMX receiver model: BREAK, MAB, start code, slots |
| `nec_ir` | `uo[1]` | IR receiver model: 36–40 kHz carrier, NEC frame (full scale, 67.5 ms) |
| `usb_low_speed` | `uo[4]` D−, `uo[5]` D+ | SETUP + DATA0 packets, CRC5/CRC16, 2-bit SE0 EOP (logic level) |
| `new_line_coding` | `uo[3]` | inverted Manchester from a table defined in the test, chip by chip |
| `three_at_once` | `uo[1]`, `uo[2]`, `uo[3]`, `uo[6]` | UART, SPI and WS2812 on three engines at once |
| `live_reprogram` | `uo[1]`, `uo[2]`, `uo[4]`, `uo[5]`, `uo[6]` | engine 1 runs four protocols in a row on `uo[4]`/`uo[5]` (SPI mode 0, UART, the table-defined coding, SPI mode 3) with no chip reset, while engine 0 (UART) and engine 2 (WS2812) count without the host: no count missing, spacing even. `uo[2]` is high during each reload |

Added on 22 Dec 2026 (`demos_more.py`). They pass on the chip model at 48 and 60 MHz. **Eleven of
the thirteen ran on the board on 31 Dec 2026 and passed**
([`reports/2026-12-31-60mhz-more/`](reports/2026-12-31-60mhz-more/capture_report.md)); `mdio_write`
and `identify_fm0` could not run, because the pull-up and the jumper they need are not fitted.

| Demo | Pins recorded | What is checked | Needs |
|---|---|---|---|
| `line_fm0`, `line_miller`, `line_biphase_mark`, `line_diff_manchester`, `line_pwm_quarter`, `line_no_name_1537` | `uo[3]` | six line codes from the [Line Code Atlas](../../../docs/line-code-atlas.md), chip by chip against each code's definition; only the 16-bit table differs between them | analyzer only |
| `midi` | `uo[1]` | two notes at 31,250 baud, the second on running status | analyzer only |
| `lin_frame` | `uo[1]` | a LIN frame: a slave model checks sync, ID parity and checksum; the break must be at least 12.9 bit times | analyzer only |
| `modbus_request` | `uo[1]` | a Modbus RTU request; a server model checks the CRC-16 the chip appended | analyzer only |
| `i2s` | `uo[1]` SD, `uo[2]` BCLK, `uo[3]` WS | three stereo frames into a DAC model | analyzer only |
| `mdio_write` | `uo[1]` MDC, `uio[0]` MDIO | a clause 22 write, decoded by a PHY model | the 4.7 kOhm pull-up on `uio[0]` |
| `wiegand` | `uo[4]` D0, `uo[5]` D1 | a 26-bit card code: pulse widths, gaps and both parity bits | analyzer only |
| `identify_fm0` | `uo[1]` | the chip stamps every edge of an FM0 frame, the SDK names the code and finds its table, the chip then receives a second frame with it; the analyzer's capture must give the same table | a jumper `uo[1]` to `ui[3]`, or to the `ui[N]` of `--jumper-in` |

On the board `identify_fm0` runs slowly on purpose (60,000 clocks per chip): every edge time is one
USB round trip to the PC.

`ui[3]` is header pin 29, which the CP2102's TXD also uses, so the jumper and the UART adapter
cannot both sit there. `--jumper-in N` lands the jumper on `ui[N]` instead — `5`, `6` and `7` are
header pins 11, 12 and 14, all free — and `bringup/smoke.py --jumper --jumper-in N` takes the same
option. The default is 3, the pin every report up to 31 Dec 2026 used.


Not here, because a 24 MS/s analyzer cannot resolve them: USB full speed (12 Mbit/s) and
10BASE-T (10 Mbit/s Manchester) need ≥ 100 MS/s; use a faster analyzer or the `--jumper` loopback
checks in `smoke.py`.

## A demo video, if there is time

Shot list (2–3 minutes): the board and wiring; `smoke.py` passing; `run.py` passing with the
WS2812 strip lighting in the colours the script sent; PulseView showing a UART and an SPI capture
decoded by sigrok; editing `THOMAS` in `demos.py` to a different 16-bit table and rerunning
(a new line coding with no FPGA rebuild) — the reprogrammability claim on camera.
