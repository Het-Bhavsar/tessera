# Verification

## Method

1. **Golden model** (`sdk/tessera/engine_model.py` and `chip_model.py`, Python): instruction-accurate, cycle-accurate for pins. It is the spec.
2. **Lockstep**: cocotb runs RTL and model side by side and compares pins and FIFOs every cycle.
3. **Directed tests** per instruction and block; **random tests** (random programs, random data).
4. **Formal** (SymbiYosys): FIFO never over/underflows, crossbar has no two drivers, line coder
   encode∘decode = identity, stuffer max run length, CRC equals a reference implementation.
5. **Protocol checks** with independent decoders (Python libraries, sigrok on FPGA captures).
6. **Gate-level simulation**: the same cocotb tests on the post-layout netlist (`make GATES=yes`).
7. **FPGA**: same RTL on Vaaman (Efinix Trion T120), Pico 2 host, logic analyzer captures.
8. **Random-protocol test**: a public random number picks protocols from a published list; they are written as programs only and judged by sigrok ([blind/](../blind/README.md)).

## Results so far

All tests drive the chip only through its pins and the host SPI port, so the same tests run at gate level.
Protocol outputs are checked by decoders/encoders in `sdk/tessera/decode.py` (shared by the cocotb and SDK tests)
written from the protocol definitions, not from our RTL or tables.

| Test | What it proves | Level | Result |
|---|---|---|---|
| ID, VERSION, CAPS, SCRATCH, TIMEBASE, GPIO, MISO idle | host interface | RTL | pass |
| `host_status_byte` | host SPI v2: status byte on every frame (`10101001` at idle), a push into a full TX FIFO is refused and reported in the same frame, a pop of an empty RX FIFO likewise, words then flow through an echo engine | RTL | pass |
| `quad_host_link` | quad host link (VERSION 5): HOSTCFG on and off, register reads and writes on 4 lanes, the status byte, gated push and pop of 18 words, lanes idle low | RTL, GL | pass |
| `reprogram_one_engine_while_others_run` | engine 1 loaded three times over the host link with no chip reset (SPI mode 0, UART, SPI mode 3 on the same pins: stop, load, flush, restart) while engine 0 keeps sending UART with every edge on its bit grid and engine 2 keeps receiving without loss | RTL, GL | pass |
| `rx_overflow_flag`, `rx_fifo_depths` | STATUS[28] set by a lost non-blocking push only, sticky, cleared by restart; CTRL flush empties the FIFOs; RX depth 16 on engine 0, 4 on engines 1-2 | RTL, GL | pass |
| `host_spi_fastest_sck` | 1,000 random scratch write/read pairs at SCK = clk/8, the v2 limit; every other test also runs at clk/8 | RTL | pass |
| `uart_tx_exact_timing` | UART 8N1 TX; every edge on an exact BIT-clock grid (absolute-time I/O) | RTL | pass |
| `uart_rx` | UART RX with mid-bit sampling via WAITT | RTL | pass |
| `spi_host_loopback` | SPI mode 0 host, side-set SCK, autopull/autopush, full duplex | RTL | pass |
| `crc_catalogue_parallel_engines` | CRC-32/ISO-HDLC, CRC-16/IBM-3740, CRC-15/CAN, CRC-5/USB catalogue check values, all engines at once (batches of 3), one program | RTL | pass |
| `line_codes` | NRZ, NRZI, Manchester, differential Manchester, biphase-mark, Miller from one block, 64 random bits each, 3 clocks/chip | RTL | pass |
| `usb_stuffing_nrzi_crc_tap` | USB chain: stuff 0 after six 1s + NRZI at 5 clocks/bit + CRC16 over data bits only | RTL | pass |
| `can_style_stuffing` | complement after five equal bits | RTL | pass |
| `three_protocols_concurrently` | UART TX + SPI host + UART RX on three engines at once | RTL | pass |
| `rx_clock_recovery` | receive USB-style NRZI + destuffing, 10BASE-T-style Manchester, CAN-style NRZ + destuffing with the transmitter's clock +0.5% and -0.5% off | RTL, GL | pass |
| `tx_to_rx_same_table` | engine 0 transmits Manchester, engine 1 decodes it with the same table | RTL, GL | pass |
| `i2c_write_with_target` | I2C write on open-drain SDA/SCL with a modelled target: one START, address, data, two ACKs, one STOP | RTL, GL | pass |
| `can_arbitration` | two engines on a wired-AND bus; lower ID wins; winner's ID is bit-exact on the bus | RTL, GL | pass |
| `lockstep_random_programs` | golden model vs RTL, every clock, 25 state items (RX FIFO output and the dropped-word flag added 21 Dec), with program words rewritten under the running engine and random flushes: 30 programs (1 directed + 29 random) in every CI run, all 44 sub-operations | RTL | pass |
| Planted bug (ADD off by one in the model) | the lockstep test catches it | RTL | caught |
| All functional tests on the synthesized netlist (IHP cells, Icarus 13) | gate level | GL (post-synthesis) | 17/17 pass |
| All functional tests on the final post-layout netlist, 3 engines + 3 SRAMs (16 Dec, `wokwi_r2`, single-cycle fetch) | gate level | GL (post-layout) | **17/17 pass** |
| All functional tests on the 60 MHz post-layout netlist: IR pipeline, one-hot decode, per-engine pin sync (17 Dec, `w60f`) | gate level | GL (post-layout) | **17/17 pass** |
| Tiny Tapeout CI on GitHub (commit a196c7d): harden from scratch, precheck, gate-level tests | flow + GL | GL (post-layout) | **gds, precheck, gl_test all pass**; 60 MHz met at every corner |
| Lockstep after the IR pipeline: model updated to the new cycle rules; IR, pre-decoded WAIT index and opcode one-hot compared every clock | RTL vs model | RTL | 30 programs, 44/44 sub-ops, 0 mismatches |
| `spi_modes_1_2_3` | SPI modes 1, 2, 3 (`CPOL` define, `host_cpha1.tas`); independent decoder samples on the right edge | RTL, GL | pass |
| `i2c_write_with_target` (rewritten) | I2C write at 400 kHz and 100 kHz on absolute time; SCL period exact; independent bus decoder | RTL, GL | pass |
| `new_line_code_from_a_table` | inverted Manchester (not a built-in coding) defined as a table in the test: TX waveform equals a reference encoder written from the definition; engine 1 decodes it with the same table. A mutated reference makes it fail | RTL, GL | pass |
| `chip_model_matches_rtl` | SDK whole-chip model (`chip_model.py`) vs the chip's pins, clock for clock: 6 line codings, USB stuffing, UART TX, SPI modes 0-3 | RTL, GL | identical |
| All tests on CI's post-layout netlist (commit a196c7d, `tt_submission/tt_um_tessera_het.v`, IHP PDK cell models), run locally on 17 Dec with the new programs | gate level | GL (post-layout) | **28/28 pass** (lockstep skipped: reads internal signals) |
| SDK pytest (`sdk/tests`): assembler round trip on every program, UART at 3M/1M/115200, UART RX, SPI 0-3, I2C 100k/400k + NACK, 6 CRC presets, 6 line codings, USB stuffing + CRC tap, Manchester TX→RX, 3 engines | SDK on the chip model | model | 36/36 pass |
| `i2c_read_and_clock_stretching` | I2C host program for any transaction: register write, register read with repeated START and NACK on the last byte, NACKed address, plain read; target model stretches SCL after every byte at 400 kHz; SCL exactly 2H at 100 kHz | RTL, GL | pass |
| `spi_target` | the chip as an SPI device, modes 0, 1, 2 and 3, 2.5 MHz SCK from an outside host model; MOSI bytes received, queued reply bytes returned; no contention | RTL, GL | pass |
| `jtag_host` | TAP model (16 states, IR 4 bits): IDCODE after reset, IR capture 0b0001, user register write/readback, 1-bit BYPASS delay | RTL, GL | pass |
| `swd_host` | SW-DP model: line reset, JTAG-to-SWD 0xE79E, DPIDR, CTRL/STAT write/readback with parity, FAULT on an AP access; the bench counts any clock where host and target drive SWDIO at once: 0 | RTL, GL | pass |
| `ps2_device_and_host` | engine 0 a PS/2 keyboard (odd parity from the CRC unit as a 1-bit CRC), waits while the bus is inhibited; engine 1 listens on the same pins; engine 2 reads a keyboard model and sends it the set-LEDs command (0xED 0x02): inhibit, request to send, the model clocks each byte in, checks parity and stop, acknowledges and answers 0xFA; both directions decoded independently | RTL, GL | pass |
| `can_frames` | CAN 2.0A at 500 kbit/s: chip TX to chip RX (8 bytes), node model to chip RX, and a frame nobody ACKs; an independent decoder checks stuffing, CRC-15, delimiters, ACK and EOF; ACK slot measured exactly on the slot and sampled at 75 % | RTL, GL | pass |
| `can_arbitration_full_frames` | two engines start CAN frames on the same clock (0x123, 0x122); the loser checks every recessive bit of SOF/ID/RTR (stuff bits included) at 75 %, stops driving at the lost bit, waits for bus idle and retries; engine 2 acknowledges both; decoder sees two clean acknowledged frames in priority order | RTL, GL | pass |
| `usb_receive` | full and low speed from a USB host model (SETUP, DATA0 with GET_DESCRIPTOR, ACK, empty DATA1) and chip to chip at full speed (OUT, 8-byte DATA0, NAK); PID check bits and CRC residuals checked | RTL, GL | pass |
| `10base_t_receive` | 64-byte frame, the same with a flipped FCS bit (caught), a 618-byte frame, and chip to chip; FCS residue from the CRC unit, first 64 bytes and length reported | RTL, GL | pass |
| `10base_t_whole_frames_quad` | `eth/rx_full.tas` over the quad host link: 64- and 1,518-byte frames arrive whole and match the PHY model's bytes, a flipped FCS bit is caught | RTL, GL | pass |
| `ws2812_led_chain` (test_more_firmware) | 4 LEDs, two frames through the `ws2812` table entry; LED-chain model checks every high/low time against the datasheet windows (T0H/T1H ±150 ns) and the 50 µs latch | RTL, GL | pass |
| `dmx512_send_and_receive` | engine 0 sends two packets (BREAK 176 µs, MAB 12 µs, start code, 8 slots), engine 1 receives them from the same wire; DMX receiver model checks break, MAB and both stop bits of every slot | RTL, GL | pass |
| `onewire_read_rom_crc` | reset/presence and READ ROM on an open-drain pin with pull-up; 8 ROM bytes equal the device model's; CRC-8/MAXIM residue 0 from the CRC unit; device model logs no timing errors | RTL, GL | pass |
| `dali_forward_and_backward_frames` | 1/20 time scale: QUERY CONTROL GEAR PRESENT (0xFF), DAPC 0x80, QUERY ACTUAL LEVEL (0x80), a query to an empty address (no answer); gear model checks every edge interval (TE or 2 TE ±10 %) | RTL, GL | pass |
| `nec_infrared_send_and_receive` | 1/20 time scale: a frame sent with the engine's own carrier (IR receiver model: every period 36-40 kHz, leader/space/bits within tolerance); a frame, a repeat code and a frame received from a remote model | RTL, GL | pass |
| `usb_packets` | full and low speed: SETUP (CRC5), DATA0 with a GET_DESCRIPTOR request (CRC16), ACK, DATA1 of 0xFF bytes (stuffing); decoder written from the USB spec (CRC residuals, PID check bits, NRZI, destuffing); EOP SE0 exactly 2 bit times; every J/K run inside a packet a whole number of bit times | RTL, GL | pass |
| `10base_t_frame` | 64-byte frame: preamble, SFD, FCS from the CRC unit checked with zlib's CRC-32, TP_IDL 2.5 bit times, 100 ns link pulses | RTL, GL | pass |
| SDK tests for the same protocols on the Python chip model (`sdk/tests/test_more_protocols.py`), same device models and decoders | model | model | 12/12 pass |
| SDK tests for WS2812, DMX512, 1-Wire (with and without a device), DALI, NEC (`sdk/tests/test_more_firmware.py`) | model | model | 6/6 pass |
| DALI and NEC at full speed on the chip model (`sdk/tests/full_scale_trial.py`, 18 Dec): DALI TE = 25,000 clocks (416.7 µs), DAPC then QUERY ACTUAL LEVEL answered 0x99, gear model saw no edge-interval errors; NEC carrier measured 38,023-38,047 Hz by the IR receiver model, frame (4, 8) decoded, remote frame (0x10, 0x5A) received | model | model | pass |
| SDK through the Pico 2 bridge's command handler (C, built natively) to the chip model (`sdk/tests/test_bridge_e2e.py`) | model | model | pass |
| SDK tooling (`sdk/tests/test_tooling.py`, 21 Dec): every command of the `tessera` command line, with wrong input too; every Python block of `sdk/README.md` run as written; the three examples; 47 malformed assembly lines each rejected with a line number, and 3,000 random token lines that may only assemble or raise `AsmError`; the disassembler on 20,000 random words; host API error paths; the serial line protocol against a scripted port | SDK | model | 80/80 pass |
| The built package (`python -m build`, wheel installed into clean environments, tests run outside the source tree), 21 Dec, not in CI | SDK | model | 156/156 on Python 3.11, 3.12 and 3.13 |
| Every check in one sitting on the merged main of 21 Dec: [reports/simulation-2026-12-21.md](reports/simulation-2026-12-21.md) | all | model to FPGA | RTL 45/45, FPGA form 45/45, flip-flop build 27 pass 18 skip, lockstep 200 programs 0 mismatches, SDK 157, formal 5/5, capture demos 13/13 at 60 and 48 MHz |
| Live reprogramming on the board (`live_reprogram`, 21 Dec): engine 1 given SPI mode 0, UART, a table-defined coding and SPI mode 3 in a row on the same two pins with no chip reset, while engines 0 and 2 transmit counters without the host; decoded from a 24 MS/s capture | all | FPGA | 7/7 with the final script: each run 5,647 UART bytes and about 2,258 LED frames, none missing, spacing within 3 clocks (one analyzer sample is 2) |
| FIFO depths, dropped-word flag, flush on the board (`fpga/vaaman/bringup/stress.py`, 21 Dec) | all | FPGA | 12/12 |
| 30-minute stress run on the board (same script, 21 Dec): one engine given a new random program in each of 41,647 rounds, all three transforming random words ([report](../fpga/vaaman/bringup/reports/2026-12-21-48mhz-stress.md)) | all | FPGA | 1,332,577 words, 0 errors |
| UART with a real part, a CP2102 USB-serial adapter (`fpga/vaaman/parts/uart.py`, 21 Dec): 115200, 460800 and 921600 baud, each direction alone, then engine 1 sending, engine 0 receiving and engine 2 driving WS2812 at once ([report](../fpga/vaaman/parts/reports/2026-12-21-48mhz-uart/uart_report.md), with one open observation on the adapter side) | all | FPGA | 15/15; 0 wrong bytes in the final run |
| CAN over two real SN65HVD230 transceivers (`fpga/vaaman/parts/can.py`, 21 Dec): both directions with ACK at 125, 250, 500 kbit/s and 1 Mbit/s; arbitration with ACK at 125 and 250 kbit/s, without ACK at 500 kbit/s and 1 Mbit/s ([report](../fpga/vaaman/parts/reports/2026-12-21-48mhz-can/can_report.md): all nodes are engines of one chip; arbitration with ACK fails at 500 kbit/s on the weak pull-up) | all | FPGA | 22/22; 2,440 one-way frames and 1,200 arbitration rounds, 0 wrong; 178 of these frames also decoded from CANL by the independent decoder, all as sent |
| The 60 MHz FPGA build on the board (commit 3cababf, seed 4, 21 Dec): [bring-up](../fpga/vaaman/bringup/reports/2026-12-21-60mhz.md), [demos on the pins](../fpga/vaaman/capture/reports/2026-12-21-60mhz/capture_report.md), [CP2102](../fpga/vaaman/parts/reports/2026-12-21-60mhz-uart/uart_report.md), [CAN](../fpga/vaaman/parts/reports/2026-12-21-60mhz-can/can_report.md), [1-minute stress](../fpga/vaaman/bringup/reports/2026-12-21-60mhz-stress.md) | all | FPGA | 12/12, 13/13, 15/15, 22/22; 51,264 words, 0 errors |
| Bridge command handler against a model of the SPI register port (`host/pico2-bridge/test_bridge.c`, CI `pico2-bridge`) | C | — | pass |
| `test/test_field_protocols.py` (21 Dec, firmware only): MIDI out and in; LIN publish and subscribe (break measured at exactly 13 bit times); Modbus RTU read, write and an exception answer (CRC-16 on chip both ways, gaps of at least 3.5 characters measured); SMBus Read Word and Write Byte with PEC from the CRC unit; I2S (every BCLK half period 10 clocks); MDIO read, write, empty address; Wiegand 26 bits; DHT22 reading. All at real timing. Far ends are device models with their own parity, checksum and CRC code | 8 protocols | RTL, GL (Wiegand divided by 10 there) | 8/8 pass |
| The same eight on the Python chip model (`sdk/tests/test_field_protocols.py`), same device models; Wiegand at 1/20 and DHT22 at 1/10 time scale | 8 protocols | model | 8/8 pass |
| FPGA capture kit, 13 more demos (`fpga/vaaman/capture/demos_more.py`, 22 Dec): six atlas line codes against their definitions, MIDI, a LIN frame (break measured), a Modbus request (CRC from the chip checked by a server model), I2S, an MDIO write, a Wiegand code, and the capture-identify-receive loop, all through the emulated 24 MS/s analyzer | capture kit | model (not yet run on the board) | 13/13 at 60 MHz; all 27 demos at 48 MHz |
| **ISA v1, lockstep** (`test/test_lockstep.py`, 22 Dec): random `ld`/`st` in every address form (some hit the running program), `st cfg` to all 11 registers with the value checked in the clock it is written, register ALU | engine, memory | RTL | 200 programs, 397,881 instructions, 62/62 sub-operations, 0 mismatches (ASIC form); 60 programs on the FPGA form |
| **ISA v1, programs** (`test/test_data_memory.py`, 22 Dec): bytes and words against plain Python; an I2C EEPROM at 400 kHz and an SPI flash at 1.25 MHz answering outside hosts; a receiver that finds the bit rate and sets it itself (3 rates); UART-to-UART over an engine link; a three-engine ring under host traffic (300 words, none lost or doubled); a standalone I2C-to-UART logger. The host port is silent in every test that says "no host" | memory, links, self-configuration | RTL | 7/7 pass |
| **USB low-speed device** (`test/test_usb_device.py`, `sdk/tests/test_usb_device.py`): enumeration in Linux's order, reports from another engine, a damaged ACK and token; on the model also random damage (4 seeds), host clock ±1.5 %, packet gaps 2 to 7 bits, tokens right after a keep-alive, other devices on the bus, polls between control packets, 48 MHz, a different device as data only | memory, links, coder, decoder, CRC | RTL, model | 1/1 and 15/15 pass |
| **10BASE-T IP station** (`test/test_ip_echo.py`, `sdk/tests/test_ip_echo.py`): link pulses, ARP, ping, UDP echo, checksum carries, longest frame and one byte more, 12 kinds of frame that must stay unanswered, junk and pulses on the wire | memory, coder, decoder, CRC | RTL, model | 1/1 and 7/7 pass |
| **A Linux kernel as the other end** (`linux/ping.sh`, `linux/usb.sh`, 22 Dec, CI run 50907098591, kernel 7.0): 15 of 15 pings, 3 of 3 ARP probes, 11 UDP echoes of 0-250 bytes, an unused address stays silent; the USB core enumerates `1209:0001 Tessera`, hid-generic binds, 80 mouse steps read from `/dev/input` equal the path in engine 2's memory. SET_ADDRESS is sent by the bridge (the kernel's virtual port keeps it to itself) | whole chip | RTL | pass |
| **Random-protocol test** (`blind/test_drawn.py`, 22 Dec): S/PDIF, AUD, Morse, AC'97, Microwire, USB Power Delivery, Commodore IEC, HDMI-CEC at real speed on the Verilog, with outside devices where the protocol needs an answer; each also with one program line broken | 10 programs, `src/` as in bd39b2a | RTL, judged by sigrok 0.7.2 / libsigrokdecode 0.5.3 | 8/8 pass, 8/8 broken versions refused ([blind/README.md](../blind/README.md)) |
| **USB Power Delivery port** (`blind/test_usbpd_port.py`, 22 Dec): one engine and an outside charger agree on 9 V; bit rate off by up to 20 %, short preamble, lost acknowledgements, damaged and cut-off messages, noise, longest message; three broken programs | `usbpd/port.tas`, `src/` as in bd39b2a | RTL; the good exchange also read by sigrok | 12/12 pass |
| **Bug hunt** (`hunt/campaign.py`, 22 Dec): engine 2 plays an I2C memory with one instruction broken, engines 0 and 1 look for the fault and shrink it. Each instruction taken out once, each constant changed once | data memory, engine links, CRC, `debug/hunt_i2c.tas` | RTL | 98 of 111 caught, 0 false alarms; 7 of the 13 not caught change nothing on the bus ([hunt/README.md](../hunt/README.md)) |
| **Good unit against bad unit** (`hunt/test_twin.py`, 22 Dec): outside devices in Python, one of each pair with one rule broken: 4 SPI RAMs, 3 SPI FRAMs, 4 UART devices. The test replays the reported steps on fresh devices and leaves out each step in turn | links in a ring, data memory, `debug/brain.tas`, `hands_spi.tas`, `hands_uart.tas`, `model_spi_ram.tas` | RTL | 19/19 pass; 110 hunts with ten seeds: 110 found, 109 cut down to where no step can be left out ([hunt/README.md](../hunt/README.md#a-good-unit-and-a-bad-one)) |
| The same program against five faulty and three good memories written in Python, with every remaining step left out in turn by the test (`sdk/tests/test_bug_hunter.py`) | `debug/hunt_i2c.tas` | model | 9/9 pass |
| The same on the chip model, plus assembler round trips and refusals (`sdk/tests/test_data_memory.py`) | SDK | model | 29/29 pass |
| `test/test_identify.py` (21 Dec): engine 1 sends a frame in a code the test does not pass on (FM0, then Miller/MFM); engine 0 stamps every edge (`capture/edges.tas`); `tessera.identify` returns chip time (400 clocks), table, alignment and bits from the edge times and an 8-bit known preamble; engine 0 is reloaded as a receiver with that table and reads a second frame | edge capture, identifier, coder, decoder | RTL (GL with the next layout build) | 2/2 pass |
| `sdk/tests/test_identify.py`: the identifier on signals made by the reference encoders (NRZI, Manchester, differential Manchester, biphase-mark, Miller) at three chip times with jitter on every edge; mirror images stay without a known start; a check function picks the table; irregular edges are refused; the capture-identify-receive loop on the chip model | identifier | model | 19/19 pass |
| **Line Code Atlas** ([line-code-atlas.md](line-code-atlas.md), `make -C atlas`, CI `atlas`, 21 Dec): every distinct coding the line coder can be given (K = 1-4, level or toggle mode, every table: 139,808) through `linecoder.v` into `linedec.v`, 12 set-ups x 9 messages of 32 bits each, 8.3 billion clocks in Verilator. A second implementation written from the rules in `isa.md` (`atlas/predict.c`, shares no code with the Verilog) says for each run whether the message must come back | line coder + decoder | RTL | 15,099,264 runs, 0 disagreements. 96,230 codings carry any data; 95,703 of them also with the sender's clock 5 % fast and 5 % slow |
| `test_atlas_codes_through_the_chip` (`test/test_atlas.py`): 8 textbook codes the atlas finds (both Manchester conventions, differential Manchester, biphase-mark, FM0, Miller/MFM, pulse width 1/3-2/3 and 1/4-3/4) and 2 codings with no name, engine 0 to engine 1 through the pins; the same two programs for all, only LC_CFG/LC_DIV change. The pin is compared with the code's definition written as a waveform; the table is found by searching for that waveform | line coder, decoder, engines, crossbar | RTL (GL with the next layout build) | 10/10 pass |
| `test_atlas_check_catches_a_wrong_table`: the same check with one chip of the FM0 table flipped | the check itself | RTL, GL | fails as it must |
| `formal/lineloop.sby` (21 Dec): coder into decoder with the table, K, mode, idle level, alignment and message all free. Assumes only that the table is decodable and that the first edge starts chip `align`. Bounded check: 8-bit messages at 2 clocks per chip, 6-bit at 3. Without the decodable assumption it fails; a third task that must fail shows a 4-chip message does get through | every delivered bit equals the sent bit, in order, no error flag, and all bits arrive (unless more than 16 chips pass with no edge) | formal (SymbiYosys, bounded) | PASS |
| `formal/*.sby` (5 proofs) | FIFO occupancy/flags at 2 and 16 words; the RX FIFO's landing register changes no output in any cycle (`fifo_eq`, unbounded at 4/8/16 entries); CRC bound; coder and decoder buffers never overfill and keep unused bits zero; USB stuffing run counter < N — for all inputs | formal (SymbiYosys) | PASS |
| Verilator `-Wall` | lint | RTL | clean |
| Tiny Tapeout CI on GitHub (commit eb762d6: RX FIFO 16/4/4, quad host link, registered reset): harden from scratch, precheck, gate-level tests (21 Dec) | flow + GL | GL (post-layout) | **gds, precheck, gl_test pass**: 41 pass, 0 fail, 1 skip (lockstep), including whole 64-byte USB packets, 64-byte Ethernet heads, the quad link and whole 1,518-byte frames; 63.7 MHz at 1.08 V / 125 °C |
| Tiny Tapeout CI on GitHub (commit bd39b2a, 22 Dec, **ISA v1**, run 50942193142) | flow | layout | gds and precheck pass: setup +0.66 ns at 1.08 V / 125 °C (62.5 MHz), worst hold +0.064 ns (after 0.25 ns uncertainty), 69.4 % utilization, 0 DRC, LVS clean, 0 antenna. gl_test passes: 66 tests, 65 pass, 0 fail, 1 skip (lockstep), among them data memory, engine links, the USB mouse and the network station |
| Tiny Tapeout CI on GitHub (commit bdf6960, 22 Dec, ISA v0: same logic as d15e68f, other line numbers) | flow + GL | GL (post-layout) | gds, precheck and gl_test pass: 57 tests, 56 pass, 0 fail, 1 skip (lockstep); setup +0.58 ns at 1.08 V / 125 °C (62.2 MHz), worst hold +0.003 ns (fast corner, after the flow's 0.25 ns clock uncertainty), 68.5 % utilization, 0 DRC, LVS clean, 0 antenna |
| Tiny Tapeout CI on GitHub (commit b740d18, 22 Dec: same Verilog as d15e68f, 12 more tests) | flow + GL | GL (post-layout) | gds, precheck and gl_test pass: 57 tests, 56 pass, 0 fail, 1 skip (lockstep), with the atlas codes, the eight field protocols and the line-code identifier |
| Tiny Tapeout CI on GitHub (commit 2fb6e6e, 21 Dec: same Verilog as d15e68f, one more test) | flow + GL | GL (post-layout) | gds, precheck and gl_test pass: 45 tests, 44 pass, 0 fail, 1 skip (lockstep); utilization 68.8 % |
| Tiny Tapeout CI on GitHub (commit d15e68f, the current layout: + flush bit, overflow flag): harden from scratch, precheck gate-level tests (21 Dec) | flow + GL | GL (post-layout) | **gds, precheck, gl_test pass**: 43 pass, 0 fail, 1 skip (lockstep), including the reprogramming test, the flush bit and the overflow flag; 62.1 MHz at 1.08 V / 125 °C (+0.56 ns), 68.8 % utilization, 0 DRC, LVS clean |
| Earlier layout (commit 6cad7e8, 19 Dec): 38 GL tests pass, 62.8 MHz | flow + GL | GL (post-layout) | superseded |
| Static IR drop on the bd39b2a layout (ISA v1), same method | power grid | layout | 0.31 mV worst VPWR drop, 0.22 mV worst VGND bounce at the fast corner; every VPWR and VGND shape connected in all three corners |
| Static IR drop on the d15e68f layout, OpenROAD PDNSim, 3 corners (`flow/irdrop.sh`) | power grid | layout | 0.25 mV worst VPWR drop, 0.27 mV worst VGND bounce; every VPWR and VGND shape connected ([report](reports/irdrop.md)) |
| Logic-analyzer kit on the chip model: 13 demos captured by an emulated 24 MS/s analyzer, decoded by the independent checkers (`fpga/vaaman/capture`, CI `fpga`) | capture path | model | 13/13 pass |
| Long lockstep (21 Dec, current RTL): 200 programs (1 directed + 199 random), 398,819 instructions, 237 program words rewritten while the engine ran, all 44 sub-operations; the 20 Dec `check_all.sh` run: 382,581 instructions | RTL vs model | RTL | 0 mismatches ([report](reports/check-all-2026-12-20.md)) |

The default build uses the IHP SRAM (behavioural model in simulation); `make FLOP=yes` runs the flip-flop
fallback (the 44-sub-operation coverage goal applies to the SRAM build: the directed coverage program
does not fit in 16 words; the every-clock comparison still runs). Gate-level: `make GATES=yes` with `PDK_ROOT` set and Icarus 13 (TinyTapeout's build; Icarus 12
leaves the cell models' delayed clock/data undriven, so everything reads X).

### Device models and the board model

The new protocols are checked against models of the other end of the wire, written from the
specifications (`sdk/tessera/devices.py`: I2C target with clock stretching, SPI host, JTAG TAP,
SW-DP, PS/2 keyboard, CAN node), on a board model (`sdk/tessera/bench.py`) that resolves
wired-AND nets and pull-ups and flags push-pull contention. The same objects run beside the
Python chip model (SDK tests) and beside the Verilog (`start_bench` in `test/tessera_host.py`,
which reads outputs after each rising edge and applies inputs before the next, the same timing
as the model). Each device reacts one clock after it sees an edge, like a real input register.
Recorded wires are also decoded by independent decoders (`sdk/tessera/decode.py`), and the
CRC checks use the specifications' residuals or zlib, never Tessera's CRC unit.

## Bugs found by verification (15-16 Dec 2026)

| Found by | Bug | Fix |
|---|---|---|
| protocol test | assembler treated `//` as a comment, breaking `BIT // 2` | `;` only |
| protocol test | stream program never ran `crcinit` | added |
| lockstep | OUT to the line coder could commit while the coder was full: the bit count reached the coder through the same always block that read its `can_push` (simulator ordering) | bit count wired from the instruction field |
| LibreLane synthesis check | one loop variable shared by a clocked and two combinational blocks made a stray flip-flop | one variable per block |
| I2C test | firmware enabled open-drain outputs before releasing them: false START | release first, then enable |
| lockstep coverage | random programs never ran some sub-operations (bug in the test, not the chip) | directed coverage program + sub-op coverage check |
| lockstep after new tests (17 Dec) | the SRAM keeps programs across reset, so a long program from an earlier test sat past the end of the lockstep's program and the prefetch read it; the model starts from an empty memory (a test bug, not a chip bug) | the lockstep test clears engine 0's memory and resets again before starting |
| CAN receiver design (17 Dec) | pushing data words during a frame could stall the engine on a full FIFO and make it miss the ACK slot | at most two words are pushed before the ACK; the rest after it |
| formal proof (linedec) | `align` = 1 with a 1-chip code started the chip index out of range: 3 chips skipped | align only applies when K >= 2 |
| host SPI v2 draft, RTL tests (18 Dec) | 9 protocol tests lost or duplicated FIFO words: the status byte is captured when CS_N falls, and a FIFO that filled during the command byte was popped although the host had already read "empty" from that frame | the push / pop is gated by the captured byte, so the host's view and the chip's action are the same by construction |
| FPGA bring-up script on the model (18 Dec) | leftover RX words and a stale output level from one check corrupted the next (script bugs) | each check stops and clears its engines first |
| first run on the FPGA (21 Dec) | Manchester through a real wire decoded as `0x1, 0x2`: high pulses came back 1 clock longer and `eof_n=2` took a 2-chip level for the end of the frame. The simulations had perfect edges, so none showed it (an SDK default and test setting, not the chip) | `LineRx` default `eof_n=3`; model and RTL tests with late falling edges, which give the board's `0x1, 0x2` with the old setting |
| first run on the FPGA (21 Dec) | the chip reset on every host frame: the Pico firmware left GP20 (rst_n) undriven | firmware drives GP20 high; the first run had the wire off, and the later 60/60 demo runs had the new firmware with the wire connected |
| first run on the FPGA (21 Dec) | the SDK sent programs over 128 words in one bridge burst, which the bridge refuses | split into bursts; the bridge test loads a 204-word program |
| first protocol demos on the FPGA (21 Dec) | capture kit: the recording began after its trigger edge and ended before the last USB-paced byte; sigrok's VCD named channels wrongly when only some were recorded; pins kept the previous demo's level; USB lines one analyzer sample apart hid a packet start | pre-trigger samples and a longer recording; all channels recorded; outputs driven low between demos; one-sample skew ignored |
| first protocol demos on the FPGA (21 Dec) | the WS2812 driver ran out of data while waiting for USB round trips | over the bridge, all colours go in one command (up to 64 LEDs) |
| stress run on the FPGA (21 Dec) | 11 wrong words in 21,605, always bit 0 read as 0. The engine's X register still held the right value and plain reads were clean (0 in 200,000): the Pico firmware put 5 bytes in flight with a 4-byte PIO RX FIFO, so a USB interrupt could stall the PIO on a frame's last bit, sampled after the chip had moved on. Reads overlapped with USB traffic on purpose failed 3,385 times in 150,000 | at most 4 bytes in flight (`tessera-bridge 3.1`); the same overlapped reads: 0 wrong |
| live reprogramming on the FPGA (21 Dec) | capture kit: signals were extended 1 ms past the end of the recording, so a UART byte cut off by the end decoded wrongly; 3 analyzer samples per chip were too few to count chips | decoding stops where the recording does; 6 samples per chip in that demo |
| I2C on the FPGA (22 Dec) | the chip as an I2C memory missed ACKs and returned wrong bytes: 4 of 200 write-and-read-back rounds right at 400 kHz, 200 of 200 with SCL driven both ways. With a pull-up resistor SCL rises slowly and read low again 2-3 clocks after the rise, one more pulse for the program. The simulations had perfect edges. The bug hunter's board script also counted a missing ACK as a planted fault found | the program waits 7 clocks after every SCL rise (firmware only): 200 of 200; `devices.Bounce` repeats the bounce in the model and RTL tests, which fail without the fix; the script now wants wrong data |

Simulators: Icarus Verilog 12.0, cocotb 2.1.0, Verilator 5.020.

## Not yet verified

- Receiving 10BASE-T and the quad host link on any hardware (model, RTL and GL only; sending frames of up to 120 bytes runs on the FPGA)
- The eight protocols of 21 Dec (MIDI, LIN, Modbus RTU, SMBus, I2S, MDIO, Wiegand, DHT22): against device models only, up to gate level. Not on the FPGA, not against real devices. LIN and Modbus need a transceiver; Wiegand and DHT22 are 5 V devices and need level shifting
- Naming an unknown code: only signals made by our own coder or reference encoders, in simulation. Not tried on a real device's signal, on the FPGA, or with noise beyond edge jitter
- Line Code Atlas: the full sweep is RTL only; the 10 codes of `test_atlas` also pass at gate level, not yet on the FPGA; the any-table formal check is bounded (first 8 bits), not an unbounded proof; clock tolerance is measured at 5 % only
- FPGA: the bring-up passes on the Vaaman at 48 MHz ([report](../fpga/vaaman/bringup/reports/2026-12-21-48mhz.md));
  13 demos pass on its pins ([report](../fpga/vaaman/capture/reports/2026-12-21-48mhz-bridge31/capture_report.md)).
  The 60 MHz build passes the same demos ([report](../fpga/vaaman/capture/reports/2026-12-21-60mhz/capture_report.md)).
  I2C runs both ways against the Pico 2's own I2C block, and 10BASE-T sending into a real network port
  ([reports](../fpga/vaaman/parts/reports/)).
  Not run on it: 10BASE-T receive, the quad link, USB on a real computer. The eight randomly drawn protocols have not run on it either
- Host SPI v2 pad timing at 7.5 MHz: from the RTL latency (MISO 3-6 clocks after a rising edge) and an
  estimated pad delay, not measured; the bring-up script sweeps SCK up to 7.5 MHz and keeps the fastest clean rate
