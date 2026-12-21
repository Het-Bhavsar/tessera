# Simulation report, 21 Dec 2026

Every check below was run on the code of main after Krupal's FPGA branch was merged (base `2fb6e6e`; the Verilog in
`src/` is the same as in the layout of commit `d15e68f`, apart from one comment). Machine: 2 cores, Icarus
Verilog 13, cocotb 2.1, Verilator, Yosys, SymbiYosys, Python 3.13. Evidence levels are those of
[verification.md](../verification.md): model, RTL, formal, GL, FPGA.

## Summary

| Check | Level | Result | Time |
|---|---|---|---|
| Verilator lint, `-Wall` | RTL | no warnings | 1 s |
| RTL tests (cocotb + Icarus), SRAM program memory, host link at clk/8 | RTL | **45 of 45 pass**, 0 fail, 0 skip | see table |
| The same tests with the flip-flop program memory (the fallback build) | RTL | 27 pass, 0 fail, 18 skipped (programs longer than 16 words) | 373 s |
| The same tests with the FPGA form of the jump logic (`TESSERA_FPGA`) | RTL | 45 of 45 pass | 705 s |
| Lockstep: the Python model against the Verilog on every clock, random programs | model + RTL | **200 programs, 0 mismatches**: 398,819 instructions over 3,082,499 clocks, 237 program words rewritten while running, 44/44 sub-operations covered | 994 s |
| SDK tests (pytest): assembler, drivers on the chip model, command line, README code, bridge | model | **157 pass**, 0 fail | about 3 min |
| DALI and NEC infrared at full speed on the chip model | model | pass | 447 s |
| Formal proofs (SymbiYosys): FIFO at 2 and 16 words, FIFO landing register equivalence, CRC unit, line coder, line decoder | formal | 5 of 5 proofs pass | 24 s |
| Gate level: the same tests on the routed netlist of `d15e68f`, with the IHP cell models (GitHub CI run 50731025964) | GL | **43 pass**, 0 fail, 1 skip (the lockstep test needs RTL internals) | 2 h 13 min |
| FPGA build (block RAM, Vaaman top level) in simulation | RTL | pass | 29 s |
| FPGA fit for the Trion T120 (Yosys `synth_efinix`) | synthesis | fits | 52 s |
| FPGA bring-up script on the chip model, with loopback jumpers | model | pass | 13 s |
| Logic-analyzer demos on the chip model, 60 MHz clock, emulated 24 MS/s analyzer | model | 13 of 13 pass | 294 s |
| The same demos with the 48 MHz clock of the FPGA build | model | 13 of 13 pass | 227 s |
| Pico 2 bridge command handler, built for the PC | C | pass | 0 s |
| **On the FPGA board** (Vicharak Vaaman, 48 MHz build, run by Krupal): bring-up | FPGA | **14 of 14 pass** | [report](../../fpga/vaaman/bringup/reports/2026-12-21-48mhz.md) |
| **On the FPGA board**: protocol demos on real pins, recorded with a 24 MS/s logic analyzer | FPGA | **12 of 12 run pass**; I2C not run (no pull-ups fitted) | [report](../../fpga/vaaman/capture/reports/2026-12-21-48mhz/capture_report.md) |

Layout of `d15e68f` (GitHub CI, same run): 62.1 MHz at the slow corner (1.08 V, 125 °C) against the 60 MHz clock,
68.8 % utilization, 0 design-rule, layout-versus-schematic and antenna errors, Tiny Tapeout precheck passes.

## RTL tests, one by one

The last column shows whether the same test also passed on the routed netlist (gate level).

| # | Test | RTL | Simulated time | Gate level |
|---|---|---|---|---|
| 1 | `test_id_and_version` | pass | 0.02 ms | pass |
| 2 | `test_quad_host_link` | pass | 0.11 ms | pass |
| 3 | `test_scratch_write_read` | pass | 0.06 ms | pass |
| 4 | `test_timebase_counts` | pass | 0.01 ms | pass |
| 5 | `test_gpio_bringup` | pass | 0.02 ms | pass |
| 6 | `test_miso_idle_low` | pass | 0.00 ms | pass |
| 7 | `test_host_status_byte` | pass | 0.10 ms | pass |
| 8 | `test_host_spi_fastest_sck` | pass | 11.01 ms | pass |
| 9 | `test_rx_fifo_depths` | pass | 0.49 ms | pass |
| 10 | `test_rx_overflow_flag` | pass | 0.18 ms | pass |
| 11 | `test_uart_tx_exact_timing` | pass | 0.13 ms | pass |
| 12 | `test_uart_rx` | pass | 0.22 ms | pass |
| 13 | `test_spi_host_loopback` | pass | 0.12 ms | pass |
| 14 | `test_spi_modes_1_2_3` | pass | 0.26 ms | pass |
| 15 | `test_crc_catalogue_parallel_engines` | pass | 0.58 ms | pass |
| 16 | `test_line_codes` | pass | 0.49 ms | pass |
| 17 | `test_usb_stuffing_nrzi_crc_tap` | pass | 0.11 ms | pass |
| 18 | `test_can_style_stuffing` | pass | 0.08 ms | pass |
| 19 | `test_three_protocols_concurrently` | pass | 0.27 ms | pass |
| 20 | `test_reprogram_one_engine_while_others_run` | pass | 0.54 ms | pass |
| 21 | `test_rx_clock_recovery` | pass | 0.45 ms | pass |
| 22 | `test_tx_to_rx_same_table` | pass | 0.14 ms | pass |
| 23 | `test_tx_to_rx_late_falling_edges` | pass | 0.14 ms | added after that run |
| 24 | `test_new_line_code_from_a_table` | pass | 0.14 ms | pass |
| 25 | `test_i2c_write_with_target` | pass | 0.62 ms | pass |
| 26 | `test_can_arbitration` | pass | 0.35 ms | pass |
| 27 | `test_i2c_read_and_clock_stretching` | pass | 2.74 ms | pass |
| 28 | `test_spi_target` | pass | 0.85 ms | pass |
| 29 | `test_jtag_host` | pass | 0.21 ms | pass |
| 30 | `test_swd_host` | pass | 0.77 ms | pass |
| 31 | `test_ps2_device_and_host` | pass | 6.57 ms | pass |
| 32 | `test_can_frames` | pass | 1.70 ms | pass |
| 33 | `test_usb_packets` | pass | 2.01 ms | pass |
| 34 | `test_10base_t_frame` | pass | 1.43 ms | pass |
| 35 | `test_can_arbitration_full_frames` | pass | 1.35 ms | pass |
| 36 | `test_usb_receive` | pass | 1.45 ms | pass |
| 37 | `test_10base_t_whole_frames_quad` | pass | 1.51 ms | pass |
| 38 | `test_10base_t_receive` | pass | 2.17 ms | pass |
| 39 | `test_ws2812_led_chain` | pass | 0.50 ms | pass |
| 40 | `test_dmx512_send_and_receive` | pass | 1.38 ms | pass |
| 41 | `test_onewire_read_rom_crc` | pass | 6.32 ms | pass |
| 42 | `test_dali_forward_and_backward_frames` | pass | 6.89 ms | pass |
| 43 | `test_nec_infrared_send_and_receive` | pass | 8.42 ms | pass |
| 44 | `test_chip_model_matches_rtl` | pass | 0.95 ms | pass |
| 45 | `test_lockstep_random_programs` | pass | 8.93 ms | skipped |

## What these runs do not cover

- No chip exists. Nothing here is a measurement on silicon.
- On the FPGA: 60 MHz (the FPGA build reaches 53.6 MHz), I2C, the four-lane host link, real devices on the pins.
- Pad delays and the 7.5 MHz host link timing are estimates until there is silicon.
- Gate level is a functional run of the routed netlist. It has no back-annotated wire delays; static timing at three corners covers those.
- The blind test (a protocol chosen by someone outside the team after the RTL freeze) has not been run.

## Run it yourself

```
./check_all.sh                         # everything except gate level, about an hour on 2 cores
LOCKSTEP_PROGRAMS=200 ./check_all.sh   # with the long model-versus-Verilog run
```
