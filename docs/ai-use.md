# How AI tools were used

The competition asks for a description of AI use. Every meaningful use is logged here with how it was checked.

| Date | Tool | What it did | How we verified it |
|---|---|---|---|
| 17 Dec 2026 | Claude (claude.ai) | Wrote the Python SDK (whole-chip model, host API, transports, drivers, CLI, examples), SPI modes 1-3 and absolute-time I2C programs, the model-vs-RTL test, the table-defined new line coding test, figure capture and plotting; restructured the repo and rewrote the README | Chip model compared with the RTL clock for clock on 12 scenarios; new programs checked by independent decoders at RTL and on CI's post-layout netlist; 36 SDK tests; every figure is RTL data decoded before plotting; a mutated reference encoder makes the new-coding test fail |
| 16 Dec 2026 | Claude (claude.ai) | Took the layout through routing, LVS and Tiny Tapeout precheck (OR-chained buses, SRAM keep-outs, post-route repair); diagnosed the slow-corner timing limit; added the instruction-register pipeline, per-engine pin sync and WAIT pre-decode for 60 MHz; updated the golden model to the new cycle rules | Lockstep vs the updated model (30 random programs, 44/44 sub-ops), all RTL tests, post-layout gate-level tests (17/17 on the routed netlist), KLayout DRC + LVS + precheck, multi-corner STA |
| 15 Dec 2026 | Claude (claude.ai) | Made the SRAM build default and ran the real LibreLane flow locally (Docker, same versions as CI); wrote the receiver (clock recovery, decode, destuff), the cycle-accurate golden model and lockstep test, I2C and CAN tests; ran gate-level sims; found 6 bugs (see verification.md) | Model vs RTL every clock on 120k random instructions; a planted model bug is caught; independent protocol models (I2C target, wired-AND CAN bus, drifting transmitter); gate-level runs of all functional tests |
| 15 Dec 2026 | Claude (claude.ai) | Froze ISA v0; wrote engine, line coder, CRC, FIFO, imem RTL, 4-engine top, assembler, protocol programs and 13 cocotb tests; synthesized with Yosys + IHP cells for area; found and fixed 4 bugs through failing tests | Tests check against independent reference decoders and published CRC check values; lint clean; humans to review all RTL |
| 15 Dec 2026 | Claude (claude.ai) | Read the TT template, CMOS5L SRAM example and IHP PDK docs; wrote the skeleton RTL (sync2, timebase, host_spi, top), cocotb tests, CLAUDE.md and docs drafts | Verilator -Wall lint clean; 5 cocotb tests pass in Icarus; humans reviewed every file |

Rules we follow: AI output is never merged without a passing test and a human review; AI never invents
PDK or timing numbers (see CLAUDE.md §8).
