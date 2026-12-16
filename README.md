![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg) ![](../../workflows/fpga/badge.svg)

# Tessera — a programmable protocol emulator

Entry to Jane Street's [protocol emulator ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/),
built through Tiny Tapeout on IHP 130 nm SG13CMOS5L (8x4 tiles; 60 MHz signed off at every corner: 63 MHz worst case, 98 MHz typical).

**One idea:** every layer of a wire protocol is programmable — *when* bits move (absolute-time I/O),
*how* they look on the wire (a table-driven line coder), *whether* they are intact (a parameterized CRC)
and *what* they mean (firmware on four small engines). A protocol the chip was never designed for
becomes a new program and a new table, not new silicon.

## Status

| Block | State | Evidence |
|---|---|---|
| Host SPI, timebase, GPIO | done | RTL, GL |
| 3 engines (ISA v0 frozen; engine count is a parameter), FIFOs, pin ownership, open drain, events | done | RTL, GL, golden-model lockstep |
| Line coder (6 codings) + stuffing; line decoder with clock recovery + destuffing | done | RTL, GL, lockstep |
| Programmable CRC (4 catalogue CRCs) | done | RTL, GL |
| Programs: UART TX/RX, SPI, CRC, line TX/RX, I2C write, CAN arbitration | done | RTL, GL |
| 3 × IHP SRAM program memory (default build) | see docs/reports | local LibreLane runs (same versions as CI) |
| Formal, FPGA, blind test, post-layout GL | not started | — |

18 cocotb tests pass at RTL (incl. 120k-instruction lockstep vs `model/engine_model.py`); 17 functional
tests pass at gate level on the synthesized IHP netlist. Layout evidence: `docs/reports/`.
**Open risk: routing congestion** (Metal3 112% after global routing). See docs/plan.md.

Evidence levels used everywhere in this repo: `model` → `RTL` → `formal` → `GL` → `FPGA` → `silicon`.

## Documents

- [Plan and review](docs/plan.md) — schedule, risks, cut list, area finding
- [Programs](programs/) — protocol firmware in Tessera assembly
- [Architecture](docs/architecture.md) · [ISA (draft)](docs/isa.md) · [Verification](docs/verification.md)
- [SRAM integration](docs/sram-integration.md) · [Decisions log](docs/decisions.md) · [AI use](docs/ai-use.md)
- [Datasheet](docs/info.md) (built by CI)
- [CLAUDE.md](CLAUDE.md) — rules for AI coding agents (and humans)

## Quick start

```sh
# needs: iverilog >= 12, python >= 3.11, cocotb 2.x, verilator 5.x (lint)
pip install -r test/requirements.txt
cd test && make            # RTL simulation
make GATES=yes             # gate-level, after the gds action produced the netlist
verilator --lint-only -Wall src/*.v --top-module tt_um_tessera_het
```

Push to GitHub and the `gds`, `test`, `docs` and `fpga` actions run automatically
(enable GitHub Pages: https://tinytapeout.com/faq/#my-github-action-is-failing-on-the-pages-part).

## Credits

Built on the [Tiny Tapeout IHP Verilog template](https://github.com/TinyTapeout/ttihp-verilog-template)
and the [CMOS5L SRAM example](https://github.com/TinyTapeout/ttihp-cmos5l-sram-example)
(SRAM power step adapted there from Ken Pettit's PRISM design). Apache-2.0.
