# CLAUDE.md — instructions for AI coding agents working on Tessera

You are working on **Tessera**, an entry to Jane Street's protocol emulator ASIC competition,
built through Tiny Tapeout on IHP 130 nm SG13CMOS5L. Read this whole file before changing anything.
`AGENTS.md` points here, so every agent follows the same rules.

## 1. Goal and judging (what "good" means)

- Goal: win. About four designs get taped out on the March 2027 CMOS5L shuttle.
- Deadline: **18 Jan 2027, 11:59 pm AoE**. Team target: 17 Jan. Feature freeze 7 Jan, RTL freeze (git tag) 10 Jan.
- Main judging criterion: **reprogrammability** — running protocols the chip was not designed for.
  Also judged: protocols demonstrated, unique capabilities, design and verification approach.
  The write-up is weighted heavily. Fewer protocols with strong architecture and evidence beats a long list.
- Rules: do not hard-wire UART/SPI/I2C blocks. Protocols must be firmware on the engines.
- Submission = public repo with RTL, tests, passing GDS + precheck, architecture + ISA docs,
  assembler/toolchain with example programs, verification write-up, and a description of AI tool use.

## 2. Our differentiator (do not dilute it)

Every layer is programmable: timing (absolute-time I/O), line coding (a table-driven line coder),
integrity (parameterized CRC) and framing (firmware). Other entries have programmable
line coding too (Linecraft, Camaleon): never claim to be first or only. Ours is a 16-bit table small enough to test
every entry of (docs/line-code-atlas.md). Protect this in every decision.
Never cut: line coder, CRC, timebase. Cut order if area/timing fails: trace buffer, dual-edge sampling,
indexed FIFO access, 4th engine, byte-compare instruction.

## 3. Hard technical constraints

| Item | Value |
|---|---|
| Process / flow | IHP SG13CMOS5L via Tiny Tapeout `ttihp27a` (GitHub Action `TinyTapeout/tt-gds-action@ttihp27a`, `pdk: ihp-sg13cmos5l`), LibreLane |
| Area | 8x4 tiles = 1724.16 × 710.64 µm (1.225 mm²). LibreLane (AREA 0), CI bd39b2a: 0.690 mm² of standard cells + 0.148 mm² SRAM (3 macros), 69.4 % utilization (74 % did not place: decisions.md 21 Dec); slow corner 62.5 MHz; 0.31 mV static IR drop (`flow/irdrop.sh`). Keep SYNTH_STRATEGY AREA 0; DELAY 4 does not fit |
| Core supply | 1.2 V only |
| Pins | 8 in (`ui_in`), 8 out (`uo_out`), 8 bidir (`uio_in/uio_out/uio_oe`), plus `clk`, `rst_n`, `ena`. No analog pads. Host link ui[2:0]/uo[0]; quad link (HOSTCFG) also ui[7:5]/uo[7:5] |
| I/O | 3.3 V on the demo board; ~10 ns pad round trip and ~66 MHz max toggle are **estimates** (no silicon yet) |
| Clock | 60 MHz (`CLOCK_PERIOD` 16.667 ns), signed off at every corner including slow (1.08 V, 125 °C). Needs the IR pipeline stage and resizer setup margins in `src/config.json` (16 Dec 2026). Board clock from RP2350, not guaranteed ±100 ppm |
| Reset | `rst_n` active low, synchronous. ASIC flops power up random and the design powers down when deselected |
| Top module | `tt_um_tessera_het` in `src/tt_um_tessera_het.v` |
| SRAM | IHP `RM_IHPSG13_1P_256x32_c2_bm_bist` (256×32, 416.64 × 118.78 µm), one per engine, default build. Fallback: `TESSERA_FLOP_IMEM` (16 words). Recipe: `docs/sram-integration.md` |
| Std cells | `sg13cmos5l_*` (same set as `sg13g2_*`: nand/nor/aoi/mux/xor, `dfrbp` flops with reset, latches, clock gates) |

## 4. Language and coding rules (Verilog)

- HDL: **Verilog-2005** for anything in `src/` (works in Icarus, Verilator, Yosys and Efinix Efinity for the Vaaman FPGA).
  Hardcaml is optional later; it must generate Verilog into `src/` and stay formally equivalent.
- Every file starts with the SPDX header and `` `default_nettype none ``.
- One module per file; file name = module name.
- Clocked logic: `always @(posedge clk)` with `<=` only. Combinational: `always @(*)` or `assign` with `=`,
  every output assigned on every path (default at top of the block) — no inferred latches.
- **Every state flop resets** (synchronous) from `rst_i`, the top level's registered copy of `rst_n` (two flops, the only flops without a reset; decisions.md 20 Dec). No `initial` blocks, no `#` delays, no `$display` in `src/`.
- **Single clock domain** (`clk`). No derived clocks, no gated clocks in RTL, no `posedge` on data signals.
- **Every external input goes through `sync2`** before any logic reads it.
- Registered outputs to pins where possible. Keep the pin crossbar registered (timing).
- Budget about 14 ns of logic per stage at 60 MHz. Retime CRC and line-coder outputs.
- SRAM: tie `A_DLY` high; tie off BIST ports. Its output goes into the instruction register (IR) only: never put SRAM data straight into execute logic (5.5 ns clock-to-out at the slow corner).
- Cycle rules are part of the ISA (docs/isa.md): jmp / out pc / mov pc take 2 clocks taken or not, ld / st take 3. Keep timing data-independent.
- No vendor primitives in `src/` (FPGA-only wrappers go in `fpga/`).
- Parameters for sizes (engines, FIFO depth, program words) so the cut list is a parameter change.
- Must pass: `verilator --lint-only -Wall` with no warnings (add targeted lint_off only with a comment why).

## 5. Repository layout

```
src/            RTL (listed in info.yaml source_files AND test/Makefile PROJECT_SOURCES)
src/config.json LibreLane config (CLOCK_PERIOD, macros) — edit carefully, see comments inside
test/           cocotb tests (test.py, tb.v, Makefile), test/sram_model/ IHP behavioural SRAM models
sdk/            Python SDK (pip install -e sdk): assembler (tessera/asm.py), golden models
                (tessera/engine_model.py = one engine, tessera/chip_model.py = whole chip), host API,
                protocol drivers, independent decoders, protocol programs (tessera/programs/*.tas), pytest suite,
                tessera/bench.py + devices.py (board and far-end device models, shared by SDK and cocotb tests),
                tessera/frames.py (compiles a packet into a program)
docs/           info.md (datasheet, required by CI), architecture, ISA, verification, decisions, AI use
fpga/           Vaaman (Efinix Trion T120) wrapper, constraints
host/           Pico 2 bridge firmware (USB serial -> host SPI), native tests
librelane_plugin_sram_pdn.py, odb_stripes.py   SRAM power-stripe LibreLane step (from Tiny Tapeout example, Apache-2.0)
librelane_plugin_via_notch.py, odb_via_notch.py   post-routing fix for 5 nm Via1/Via2 pad notches (KLayout M2.b)
```

## 6. Commands

```
cd test && make clean && make                 # RTL simulation (Icarus + cocotb), must pass before every commit
make FLOP=yes                                 # same tests with the flip-flop program memory fallback
make GATES=yes                                # gate level: needs PDK_ROOT and Icarus 13 (TinyTapeout build)
make COCOTB_TEST_MODULES=test_lockstep        # golden model vs RTL every clock (LOCKSTEP_PROGRAMS=30)
tessera asm uart/tx.tas -D BIT=20             # assemble (after pip install -e sdk)
cd sdk && python -m pytest tests -q          # SDK + chip-model tests
python3 docs/figures/make_figures.py          # README figures (after make COCOTB_TEST_MODULES=test_figures)
python3 docs/figures/make_layout.py RUN_DIR       # layout.jpg + floorplan.png from a LibreLane run (GDS_logs artifact; needs klayout, cairocffi)
python -m cocotb_tools.check_results results.xml
make GATES=yes                                # gate-level sim after the GDS action produced gate_level_netlist.v
verilator --lint-only -Wall src/*.v --top-module tt_um_tessera_het
```
GitHub Actions on every push: `gds` (harden + precheck + GL test), `test`, `docs`, `fpga`.
A red `gds`/precheck is a stop-the-line event: fix it before adding features.

## 7. Verification rules (half the score)

- The **golden model** (`sdk/tessera/engine_model.py`, `sdk/tessera/chip_model.py`) is the spec. RTL is checked against it cycle by cycle (lockstep) on every program.
- Every new instruction or block ships with: model update, directed cocotb test, random test, and a coverage entry.
- The ISA is frozen (docs/isa.md). Changes need a decisions.md entry and assembler + model + test updates in the same commit.
- `sdk/tessera/engine_model.py` (and `chip_model.py`, checked by `test_model_vs_rtl`) must stay cycle-exact with `src/engine.v`: any RTL behaviour change updates the model, and the lockstep test must pass.
- Every always block gets its own loop variables (a shared `integer` made a stray flip-flop in synthesis).
- Never feed a block's own outputs back into it through another block in the same cycle (see decisions.md: `can_push`).
- TX FIFOs are 2 deep; RX FIFOs 16 on engine 0, 4 on engines 1-2 (STATUS RX count saturates at 7). Host SPI v2: every frame returns a status byte (captured at CS_N fall) and the push/pop only
  happens if that byte allowed it; host code must use it for flow control (see `Host.push`, `Host.try_pop`, `Host.drain`).
- Formal (SymbiYosys) targets: FIFOs, crossbar, line coder encode∘decode = identity, stuffer max-run, CRC vs reference.
- Gate-level simulation with the same tests before every milestone.
- Protocol checks use independent decoders (Python, or sigrok on recorded FPGA captures), never our own encoder.
- **Evidence levels** — every claim in docs/README carries one: `model` / `RTL` / `formal` / `GL` / `FPGA` / `silicon`.
  Never claim a protocol works beyond its evidence level. "Designed to support" is not "works".

## 8. Process rules for agents

- Small, reviewable commits; tests green before commit. Do not change `info.yaml` pinout, `config.json`
  flow settings or the ISA without updating `docs/decisions.md` (date, what, why, who).
- Never edit files under `test/sram_model/` (IHP originals) or the SRAM plugin except to update from upstream.
- Do not invent PDK facts, timing numbers or competitor claims. If unsure, write TODO + where to verify.
- Log meaningful AI assistance in `docs/ai-use.md` (date, tool, what it did, how it was verified). This is required for submission.
- Keep `docs/info.md` (the Tiny Tapeout datasheet) accurate; CI builds it.
- Prefer clarity over cleverness: judges read the RTL.

## 9. Key references

- Competition: https://blog.janestreet.com/protocol-emulator-asic-competition/ (contact asic-competition@janestreet.com)
- Template: https://github.com/TinyTapeout/ttihp-verilog-template
- SRAM example: https://github.com/TinyTapeout/ttihp-cmos5l-sram-example
- IHP PDK: https://github.com/IHP-GmbH/IHP-Open-PDK (SRAM: ihp-sg13g2/libs.ref/sg13g2_sram, linked from sg13cmos5l_sram)
- LibreLane config reference: https://librelane.readthedocs.io/en/latest/reference/configuration.html
- Tiny Tapeout FAQ / local hardening: https://tinytapeout.com/faq/ , https://www.tinytapeout.com/guides/local-hardening/
- RP2040/RP2350 PIO (baseline to beat): RP2350 datasheet chapter 11
- Public rivals to study (do not copy code without licence and credit): josusanmartin/wirelingo, kdp1965/ihp-um-janestreet-prism, as5161/tt-polyglot, dijonkitchen/mimic, MarcosAsh/protocol-emulator
