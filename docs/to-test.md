# What is tested, and what is left

The working checklist. A box is ticked only when a report or a CI run shows it; the evidence itself is in
[verification.md](verification.md). State on **2 Jan 2027**.

- `[x]` passed, with evidence
- `[ ]` not run, or not passed. **PARTLY** = some of it passed; the line says what is missing

Evidence levels: `model`, `RTL`, `formal`, `GL` (gate level), `FPGA`, `silicon`. Nothing is at `silicon`.

Dates that matter: feature freeze **7 Jan**, RTL tag **10 Jan**, submit **17 Jan** (deadline 18 Jan AoE).

## 1. Do these next

In this order. Details and wiring are in the sections named.

| # | Test | Why it matters | Needs | Section |
|---|---|---|---|---|
| 1 | A wire nobody described | strongest reprogrammability evidence, on real devices | 2 × ESP32, 8 wires | [6](#6-real-devices-on-the-far-end) |
| 2 | USB mouse on a real computer | the clearest demo for the video | cut USB cable, 4 resistors, a hub | [6](#6-real-devices-on-the-far-end) |
| 3 | Good unit against bad unit | second reprogrammability demo; same ESP32 boards | 2 × ESP32, 7 wires | [6](#6-real-devices-on-the-far-end) |
| 4 | GDS, precheck and gate level on the commit that is submitted | required for submission | the `gds` workflow is **disabled** on GitHub | [2](#2-simulation-formal-and-layout) |

## 2. Simulation, formal and layout

- [x] RTL suite: 66 tests, every protocol program (`RTL`)
- [x] Lockstep, model against RTL on every clock: 200 random programs, 397,881 instructions, 62 of 62 sub-operations, 0 mismatches (`RTL`)
- [x] A planted bug is caught by the lockstep test (`RTL`)
- [x] SDK suite on the chip model: 294 of 294 (31 Dec, `model`)
- [x] Formal: FIFOs, CRC bound, coder and decoder buffers, stuffing counter (`formal`)
- [x] Formal: coder into decoder gives the message back, for any decodable table (bounded: 8-bit messages)
- [x] Formal: the final netlist does the same as the Verilog, layout `bd39b2a` (`formal`)
- [x] Line Code Atlas: all 139,808 codings, 15,099,264 runs, 0 differences (`RTL`)
- [x] Verilator `-Wall` clean
- [x] GDS, precheck and gate level in CI on `bd39b2a`: 65 pass, 0 fail, 1 skip; 62.5 MHz at the slow corner. `src/` has not changed since
- [x] Static IR drop on `bd39b2a`: 0.31 mV
- [x] A Linux kernel pings the Verilog and enumerates it as a USB mouse (`RTL`)
- [x] Eight protocols drawn by a public random number, read back by sigrok (`RTL`)
- [x] Bug hunt campaign: 98 of 111 broken memories caught, 0 false alarms (`RTL`)
- [ ] **GDS, precheck and gate level on the final tag.** The `gds` workflow is disabled by hand on GitHub and its last run (23 Dec, `cd499a5`) was cancelled. Enable it and allow about 4 hours
- [ ] Clock tolerance of the atlas codes beyond the 5 % measured
- [ ] Unbounded proof of coder into decoder (optional)

## 3. The board itself

Vaaman FPGA, 60 MHz, build `tessera_vaaman_60mhz_isa1_efdfd15_seed0.hex` (ISA v1) unless a line says otherwise.

- [x] Bring-up, `smoke.py`: 12 of 12 (31 Dec)
- [x] Bring-up with the jumper, `smoke.py --jumper --jumper-in 5`: 15 of 15, UART at 3 Mbaud and Manchester at 20 Mchip/s through real pads (31 Dec)
- [x] FIFO limits, dropped-word flag and flush: 12 of 12 (21 Dec, ISA v0 build)
- [x] 30-minute stress run: 1,332,577 words, 0 errors (21 Dec, **48 MHz, ISA v0 build**)
- [x] 30-minute stress run at 60 MHz: 54,324 reloads, 1,738,292 words, 0 errors, no reset ([31 Dec](../fpga/vaaman/bringup/reports/2026-12-31-60mhz-stress.md))
- [x] `stress.py` for another 30 minutes with a new seed: 55,483 reloads, 1,774,826 words, 0 errors, no reset ([1 Jan](../fpga/vaaman/bringup/reports/2027-01-01-60mhz-stress.md))
- [ ] The reset that ended an earlier long run after about 16 minutes: cause still unknown, not seen in the run above. If it comes back: check `rst_n` (pin 23, Pico GP20) and the board's supply, and put an analyzer clip on pin 23
- [x] All three engines at full load for 30 minutes: coder, decoder, links, CRC, data memory and pins busy at once, 18 billion bits per engine out on a pad and back, 0 errors ([1 Jan](../fpga/vaaman/bringup/reports/2027-01-01-60mhz-fullload.md))
- [ ] Overnight run of `stress.py` or `fullload.py` (optional)
- [ ] Quad host link on hardware. Needs `uo_out[5:7]` moved off the user LEDs in `pins.csv`, an FPGA rebuild and 6 more wires
- [ ] Host SPI pad timing measured (only estimated today; the bring-up picks the fastest clean rate)

## 4. Re-runs on the current bitstream

These passed on 21 Dec on the 60 MHz build of `3cababf` (**ISA v0**). The design has gained data memory, engine links
and register arithmetic since. Nothing suggests they would fail; they have just not been run on the build we describe.

- [x] `uart_3M` (31 Dec, used as a control)
- [x] `uart_115200` (31 Dec)
- [x] `spi_mode0`, `spi_mode1`, `spi_mode2`, `spi_mode3` (1 Jan)
- [x] `ws2812` (31 Dec)
- [x] `dmx512` (31 Dec, 4 MS/s)
- [x] `nec_ir` (31 Dec, 4 MS/s)
- [x] `usb_low_speed` (31 Dec, `--no-trigger`)
- [x] `new_line_coding` (1 Jan, 24 MS/s)
- [x] `three_at_once` (1 Jan)
- [x] `live_reprogram` (31 Dec, `--no-trigger`)
- [x] `parts/uart.py` with the CP2102: 15 of 15, with the analyzer at 8 MS/s (31 Dec)
- [x] `parts/can.py` with two SN65HVD230: 22 of 22 ([2 Jan](../fpga/vaaman/parts/reports/2027-01-02-60mhz-can/can_report.md)). With this every board test of 21 Dec has been repeated on the current build
- [x] `stress.py` FIFO checks: 12 of 12 (31 Dec)

Reports: [captures](../fpga/vaaman/capture/reports/2026-12-31-60mhz-rerun/capture_report.md), [UART](../fpga/vaaman/parts/reports/2026-12-31-60mhz-uart/uart_report.md).

[1 Jan captures](../fpga/vaaman/capture/reports/2027-01-01-60mhz-rerun/capture_report.md). Eight protocols captured for the first time:
[1 Jan, second set](../fpga/vaaman/capture/reports/2027-01-01-60mhz-wires/capture_report.md).

## 5. Protocols on the pins

"Pins" = captured on the board with the analyzer and decoded. "Real device" = something that is not ours answered.

| Protocol | Simulation | Pins (FPGA) | Real device (FPGA) |
|---|---|---|---|
| UART | [x] | [x] | [x] CP2102, 15 of 15 |
| I2C host | [x] | [x] | [x] Pico 2, 200 of 200 at 100 and 400 kHz |
| I2C memory (chip is the device) | [x] | [x] | [x] Pico 2, 200 of 200 at 100 and 400 kHz |
| CAN 2.0A | [x] | [x] | [x] two SN65HVD230 transceivers; the far node was our own engine |
| 10BASE-T send | [x] | [x] | [x] real network port, 200 of 200 |
| 10BASE-T receive | [x] | [x] | [x] real network port, 12,000 of 12,000 three times |
| 10BASE-T both ways at once | [x] | [x] | [x] real network port, 12,000 of 12,000 each way (31 Dec) |
| ARP, ping, UDP echo (IP station) | [x] | [x] | [x] a real computer, 1,400 of 1,400 pings |
| SPI host, modes 0-3 | [x] | [x] both ways | [ ] any SPI flash or sensor |
| WS2812 | [x] | [x] | [ ] LED strip |
| DMX512 | [x] | [x] both ways, own sender | [ ] fixture, or MAX3485 to MAX3485 |
| NEC infrared | [x] | [x] both ways, own sender | [ ] IR LED and receiver |
| USB low speed | [x] | [x] both ways, own sender | [ ] computer (section 6) |
| MIDI | [x] | [x] both ways, own sender | [ ] synthesizer or USB-MIDI adapter |
| LIN | [x] | [x] both ways, own answers | [ ] LIN transceiver and node |
| Modbus RTU | [x] | [x] both ways, own answers | [ ] MAX3485 and a Modbus device |
| I2S | [x] | [x] | [ ] I2S DAC |
| MDIO | [x] | [x] write | [ ] Ethernet PHY |
| Wiegand | [x] | [x] | [ ] access controller (5 V, level shift) |
| SPI target | [x] | [x] modes 0-3, own host | [ ] second Pico 2 as host |
| JTAG | [x] | [x] sending, TDO through a jumper | [ ] any JTAG part |
| SWD | [x] | [x] sending | [ ] second Pico 2 as target |
| PS/2 | [x] | [ ] | [ ] keyboard (5 V, level shift) |
| 1-Wire | [x] | [x] sending | [ ] DS18B20 |
| DALI | [x] | [x] both ways, own answers | [ ] DALI gear and bus interface |
| SMBus | [x] | [ ] | [ ] SMBus sensor |
| DHT22 | [x] | [x] reading, own sender | [ ] DHT22 |
| USB full speed | [x] | [x] received by our own engine; an analyzer needs more than 24 MS/s | [ ] |
| SPI flash (chip is the device) | [x] | [x] own host | [ ] outside SPI host |
| S/PDIF, Morse, Microwire, USB-PD, HDMI-CEC | [x] | [x] sending | [ ] |
| AUD, AC'97, IEC | [x] | [ ] AUD needs 6 clips, IEC two more pull-ups, AC'97 a codec | [ ] |

Line codes and features:

- [x] Six atlas codes at 7.5 Mchip/s: FM0, Miller, biphase-mark, differential Manchester, pulse width, one with no name (31 Dec)
- [x] A line code defined in the test, not in the chip (1 Jan)
- [x] Naming an unknown code (FM0) and receiving a second frame with the table it found (31 Dec, 4 of 4)
- [x] Three protocols on three engines at once (1 Jan)
- [x] Reprogramming one engine while two others run (31 Dec)
- [x] The ten codes of `loopback.py`, sent, named from their edges and received through a jumper ([31 Dec](../fpga/vaaman/parts/reports/2026-12-31-60mhz-loopback/loopback_report.md))
- [x] Setting itself to an unknown bit rate: 4 of 4, 12 to 400 clocks per chip (31 Dec, same report)
- [ ] Naming a code sent by a real device (covered by the unknown-wire test, section 6)

## 6. Real devices on the far end

### Ready to run: the script exists and passes in simulation

- [ ] **A wire nobody described**, `parts/unknown_wire.py`
  - Parts: two ESP32 (WROOM-32) with `wire_device/wire_device.ino`, Arduino core 3.x; board B with `CONTROLLER 1`
  - Wires: A: pin 5 to GPIO16, pin 12 to GPIO17. B: pin 6 to GPIO16, pin 14 to GPIO17, pin 11 to GPIO18. Reset: pin 34 to GPIO4 of both. GND on pins 21 and 22
  - **Take the pin 5 to pin 11 jumper off first.** UART, I2C and Ethernet wires can stay
  - [ ] `--same`, both boards `FIRMWARE 1`: nothing may be found
  - [ ] board A `FIRMWARE 2`: the bug must be found
- [ ] **USB mouse on a real computer**, `parts/usb_mouse.py`
  - Parts: a cut USB cable, 2 × 33 Ω, 1.5 kΩ, 1 kΩ, and a USB hub in between to protect the computer
  - Wires: D− through 33 Ω to pin 31, with 1.5 kΩ to 3.3 V. D+ through 33 Ω to pin 35, with 1 kΩ to GND. GND to GND. **Red 5 V wire: cut and taped**
  - **Take the 4.7 kΩ pull-up off pin 31 first**, and the analyzer clip if the signal looks poor
  - [ ] the computer lists `1209:0001 Tessera`
  - [ ] the pointer draws squares by itself; record the screen
- [ ] **Good unit against bad unit**, `parts/twin.py`
  - Parts: two ESP32 with `meter/meter.ino`
  - Wires: A: pin 5 to GPIO16, pin 29 to GPIO17. B: pin 6 to GPIO16, pin 9 to GPIO17. Reset: pin 35 to GPIO4 of both. GND on pin 27
  - **Clashes with the jumper (pin 5), the CP2102 (pin 29) and the Ethernet receiver (pin 9)**: all three come off
  - [ ] `--same`, both boards `FIRMWARE 1`: no alarm may come
  - [ ] board A `FIRMWARE 2`: a sequence must be found and cut down
- [x] Bug hunt without parts and against the Pico 2: 4 of 4 planted faults found, no false alarm (22 Dec)
- [ ] Bug hunt against a real 24C02, `parts/hunt.py --eeprom`. 4.7 kΩ on pins 31 and 35. Overwrites bytes 0-15

### Ethernet

- [x] Link comes up from the chip's own pulses; 20 of 20 frames with a wrong checksum refused (23 Dec)
- [x] Sending and receiving at once: 12,000 of 12,000 each way (31 Dec). The 2 to 5 damaged frames of earlier runs came from our script, which left the computer's port in half duplex ([report](../fpga/vaaman/parts/reports/2026-12-31-60mhz-ethernet/eth_recv_report.md))
- [x] A computer pings the chip on the board, `parts/eth_ping.py`: 1,400 of 1,400 pings, ARP, UDP echo of 0 to 250 bytes ([31 Dec](../fpga/vaaman/parts/reports/2026-12-31-60mhz-ethernet/eth_ping_report.md))
- [ ] Whole frames received on the board (needs the quad host link, section 3)

## 7. Receiving on real pins

The captures mostly check what the chip *sends*. A script has to be written for each open line; most need only jumpers.

- [x] UART
- [x] Manchester at 20 Mchip/s
- [x] FM0 (through `identify_fm0`)
- [x] CAN, I2C, 10BASE-T
- [x] SPI data in (MISO) and SPI target, all four modes at 1.875 and 2.5 MHz: `parts/spi.py`, 9 of 9 ([1 Jan](../fpga/vaaman/parts/reports/2027-01-01-60mhz-spi/spi_report.md))
- [x] DMX512, 50 of 50; NEC infrared, 20 of 20; MIDI, 200 of 200: `parts/loopback.py`, one jumper, our own sender ([31 Dec](../fpga/vaaman/parts/reports/2026-12-31-60mhz-loopback/loopback_report.md))
- [x] USB low and full speed, 1,000 of 1,000 packets each: `parts/jumpers.py` ([1 Jan](../fpga/vaaman/parts/reports/2027-01-01-60mhz-jumpers/jumpers_report.md))
- [x] LIN answers 50 of 50, Modbus answers 100 of 100, DALI answers 30 of 30, DHT22 50 of 50, SPI flash reads 200 of 200: the same script

## 8. Faults to provoke

- [x] Wrong checksum refused: Ethernet on the board
- [x] CAN frame nobody acknowledges: seen as such, on the board
- [x] Damaged USB packets, clock error and packet gaps, `model` and `RTL`
- [ ] CAN arbitration with ACK above 250 kbit/s. Failed again on 2 Jan on the weak pull-up (0 of 200 at 500 kbit/s and 1 Mbit/s); needs 4.7 kΩ from pins 34 and 33 to 3.3 V
- [ ] Noise on a line being identified, beyond edge jitter
- [ ] Behaviour after a power cycle in the middle of a transfer

## 9. Bench upkeep

- [x] Wiring, preconditions and symptoms written down ([WIRING](../fpga/vaaman/WIRING.md), [parts](../fpga/vaaman/parts/README.md), [BENCH](../fpga/vaaman/BENCH.md))
- [x] Analyzer channel map measured again: D0-D5 as in `wiring.json`, D6 and D7 free ([31 Dec](../fpga/vaaman/capture/reports/2026-12-31-60mhz-rerun/channel-map.log))
- [x] Clip on `uo[3]` (pin 24), entry in `wiring.json` (1 Jan)
- [ ] Look over the header for wires `WIRING.md` does not list (it has been wrong twice)
- [ ] Photo of today's wiring for the write-up

## 10. To record for the submission

- [ ] Video: USB mouse moving a real pointer
- [ ] Video: unknown wire, from first edge to the bug found
- [ ] Video: one engine reprogrammed while two keep running
- [ ] Photos of every real-device setup

## When a test passes

1. Commit the report, and the `.vcd` with `git add -f` (`.gitignore` skips `.vcd` files).
2. Tick it here, with the date and the result.
3. Update the row in [verification.md](verification.md) and [fpga/README.md](../fpga/README.md).
4. If a wire moved, change [WIRING.md](../fpga/vaaman/WIRING.md) in the same commit.
