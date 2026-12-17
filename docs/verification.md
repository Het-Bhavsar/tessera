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
8. **Blind test**: after the 10 Jan RTL tag, someone outside the team specifies a protocol; we implement it in firmware only and record the result.

## Results so far

All tests drive the chip only through its pins and the host SPI port, so the same tests run at gate level.
Protocol outputs are checked by decoders/encoders in `sdk/tessera/decode.py` (shared by the cocotb and SDK tests)
written from the protocol definitions, not from our RTL or tables.

| Test | What it proves | Level | Result |
|---|---|---|---|
| ID, VERSION, CAPS, SCRATCH, TIMEBASE, GPIO, MISO idle | host interface | RTL | pass |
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
| `lockstep_random_programs` | golden model vs RTL, every clock, 23 state items: 30 programs (1 directed + 29 random), 120,933 instructions, all 44 sub-operations | RTL | pass |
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
| All tests on CI's post-layout netlist (commit a196c7d, `tt_submission/tt_um_tessera_het.v`, IHP PDK cell models), run locally on 17 Dec with the new programs | gate level | GL (post-layout) | **20/20 pass** (lockstep skipped: reads internal signals) |
| SDK pytest (`sdk/tests`): assembler round trip on every program, UART at 3M/1M/115200, UART RX, SPI 0-3, I2C 100k/400k + NACK, 6 CRC presets, 6 line codings, USB stuffing + CRC tap, Manchester TX→RX, 3 engines | SDK on the chip model | model | 36/36 pass |
| `formal/*.sby` (4 proofs) | FIFO occupancy/flags; CRC bound; coder and decoder buffers never overfill and keep unused bits zero; USB stuffing run counter < N — for all inputs | formal (SymbiYosys) | PASS |
| Verilator `-Wall` | lint | RTL | clean |

The default build uses the IHP SRAM (behavioural model in simulation); `make FLOP=yes` runs the flip-flop
fallback (the 44-sub-operation coverage goal applies to the SRAM build: the directed coverage program
does not fit in 16 words; the every-clock comparison still runs). Gate-level: `make GATES=yes` with `PDK_ROOT` set and Icarus 13 (TinyTapeout's build; Icarus 12
leaves the cell models' delayed clock/data undriven, so everything reads X).

## Bugs found by verification (15-16 Dec 2026)

| Found by | Bug | Fix |
|---|---|---|
| protocol test | assembler treated `//` as a comment, breaking `BIT // 2` | `;` only |
| protocol test | stream program never ran `crcinit` | added |
| lockstep | OUT to the line coder could commit while the coder was full: the bit count reached the coder through the same always block that read its `can_push` (simulator ordering) | bit count wired from the instruction field |
| LibreLane synthesis check | one loop variable shared by a clocked and two combinational blocks made a stray flip-flop | one variable per block |
| I2C test | firmware enabled open-drain outputs before releasing them: false START | release first, then enable |
| lockstep coverage | random programs never ran some sub-operations (bug in the test, not the chip) | directed coverage program + sub-op coverage check |
| formal proof (linedec) | `align` = 1 with a 1-chip code started the chip index out of range: 3 chips skipped | align only applies when K >= 2 |

Simulators: Icarus Verilog 12.0, cocotb 2.1.0, Verilator 5.020.

## Not yet verified

- I2C read and clock stretching, SPI target, full CAN frame with stuffing during arbitration, USB packets (SYNC, PID, EOP), 10BASE-T frames
- SDK hardware path (`SerialTransport` and the Pico 2 bridge): not written / not run
- FPGA (Vaaman) and blind test
