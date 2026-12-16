# How AI tools were used

The competition asks for a description of AI use. Every meaningful use is logged here with how it was checked.

| Date | Tool | What it did | How we verified it |
|---|---|---|---|
| 15 Dec 2026 | Claude (claude.ai) | Made the SRAM build default and ran the real LibreLane flow locally (Docker, same versions as CI); wrote the receiver (clock recovery, decode, destuff), the cycle-accurate golden model and lockstep test, I2C and CAN tests; ran gate-level sims; found 6 bugs (see verification.md) | Model vs RTL every clock on 120k random instructions; a planted model bug is caught; independent protocol models (I2C target, wired-AND CAN bus, drifting transmitter); gate-level runs of all functional tests |
| 15 Dec 2026 | Claude (claude.ai) | Froze ISA v0; wrote engine, line coder, CRC, FIFO, imem RTL, 4-engine top, assembler, protocol programs and 13 cocotb tests; synthesized with Yosys + IHP cells for area; found and fixed 4 bugs through failing tests | Tests check against independent reference decoders and published CRC check values; lint clean; humans to review all RTL |
| 15 Dec 2026 | Claude (claude.ai) | Read the TT template, CMOS5L SRAM example and IHP PDK docs; wrote the skeleton RTL (sync2, timebase, host_spi, top), cocotb tests, CLAUDE.md and docs drafts | Verilator -Wall lint clean; 5 cocotb tests pass in Icarus; humans reviewed every file |

Rules we follow: AI output is never merged without a passing test and a human review; AI never invents
PDK or timing numbers (see CLAUDE.md §8).
