# Decisions log

| Date | Decision | Why | Who |
|---|---|---|---|
| 15 Dec 2026 | Verilog-2005 for all RTL | Works in Icarus, Verilator, Yosys and Efinity; team speed | Het |
| 15 Dec 2026 | 8x4 tiles, 60 MHz target, 50 MHz fallback | USB FS and 10BASE-T need integer clocks per bit at 60 MHz | Het |
| 15 Dec 2026 | Host pins: ui[0] SCK, ui[1] CS_N, ui[2] MOSI, uo[0] MISO | Keep host on dedicated pins; 21 pins free for lanes | Het |
| 15 Dec 2026 | Top module `tt_um_tessera_het` | TT requires `tt_um_` prefix; rename to your GitHub handle if preferred | Het |
| 15 Dec 2026 | GPS dropped | Not needed; cycle stamps from timebase suffice | Het |
| 15 Dec 2026 | ISA v0 frozen (docs/isa.md); IN source encoding shares MOV's | One source mux, less area | Het |
| 15 Dec 2026 | FIFOs 2 deep each way | Area; host must check STATUS before push/pop | Het |
| 15 Dec 2026 | Default build: 16-word flop program memory; SRAM build behind `TESSERA_IHP_SRAM` | 32-word flops did not fit 8x4 (0.93 mm² cells) | Het |
| 15 Dec 2026 | Engine config registers write-only | Area (read mux) | Het |
| 15 Dec 2026 | SRAM address driven from the fetch logic, not a flop | Needed for 1 instruction/clock; verified with IHP model; check SRAM setup time in STA | Het |
| 15 Dec 2026 | PL_TARGET_DENSITY_PCT 65 | Estimated utilization ~57% | Het |
| 15 Dec 2026 | SRAM build is the default; flop memory is the `TESSERA_FLOP_IMEM` fallback | Real programs need 256 words; SRAM hardened locally with LibreLane 3.1.0rc1 | Het |
| 15 Dec 2026 | Receiver (linedec) shares the TX table; no new opcodes: `in line`, `lc rx*`, virtual pins 24-31 | Same coding both directions; ISA stays frozen | Het |
| 15 Dec 2026 | `SYNTH_STRATEGY` AREA 0 | DELAY 4 gave 1.02 mm2 of cells (0.36 mm2 buffers): no room with 4 SRAMs. AREA 0: 0.56 mm2 | Het |
| 15 Dec 2026 | PDN_MACRO_CONNECTIONS patterns `eng.*N.*u_imem.sram` | OpenROAD stores escaped names (`eng\\[0\\]...`) | Het |
| 15 Dec 2026 | Gate-level sims use Icarus 13 (TinyTapeout build) | Icarus 12 leaves IHP cell models' delayed signals undriven (all X) | Het |
| 15 Dec 2026 | Pin groups do not wrap past pin 23 | 24-bit rotators → plain shifters (routing) | Het |
| 15 Dec 2026 | IN / OUT / ALU share 2 shifters (was 6) | Area and wiring; lockstep proves identical behaviour | Het |
| 15 Dec 2026 | 3 engines (was 4); SRAMs at left, centre, right | 4 engines: Metal3 at 112% after global routing; a design that does not route is disqualified | Het |
| 16 Dec 2026 | Engine read-back mux local to each engine; each engine has its own timebase copy | CMOS5L tiles have one horizontal routing layer (Metal3); this removes ~380 long horizontal wires. Lockstep proves no behaviour change | Het |
| 16 Dec 2026 | PL_TARGET_DENSITY_PCT back to 65 | Measured: 52 spread cells and made Metal3 worse (83% vs 78.7%) | Het |
| 16 Dec 2026 | FPGA build option `TESSERA_FPGA` + Vaaman wrapper | Same RTL on the Vaaman, 256-word block-RAM program memory | Het |
| 16 Dec 2026 | Read-back data and pin drives travel as OR-chains engine 2 → 1 → 0 → I/O corner | The one residual routing failure was a net detoured over an SRAM because the die centre ran out of Metal3; chains put one bus width across each gap instead of one per engine | Het |
| 16 Dec 2026 | ROUTING_OBSTRUCTIONS on Metal2-4 over SRAM bodies | Keep signal routing off the macros (pins on Metal2 at the top edge stay open) | Het |
| 16 Dec 2026 | Instruction register between program memory and execution (2-stage pipeline); 60 MHz signed off at every corner | 40 MHz sign-off would lose USB full speed (needs integer clocks per bit at 60 MHz). SRAM clock-to-out (5.5 ns slow corner) was on every path. Cost: every jmp / out pc / mov pc takes 2 clocks, taken or not, so timing stays data-independent | Het |
| 16 Dec 2026 | Per-engine second pin-sync stage; WAIT index and opcode one-hot pre-decoded when IR loads; fetch mux with `stall` only on the last select | Slow-corner critical paths: a sync flop driving pins across the die, opcode decode on long wires, and stall → fetch address. Pure implementation changes: model, ISA and cycle timing unchanged (lockstep checks `ir_oh`, `ir_widx` every clock) | Het |
| 16 Dec 2026 | Flow settings: `PL_TIMING_DRIVEN`, `MAX_TRANSITION_CONSTRAINT` 1.2 ns, resizer setup margins (PL 5.5 / GRT 4.5 ns), `GRT_ADJUSTMENT` 0.2 | No max-transition limit let 1x gates drive 0.27 pF nets (3.4 ns slew at 1.08 V/125 °C); the resizer's post-GRT estimate was 4-6 ns optimistic vs extraction; at the default GRT_ADJUSTMENT 0.3 the global router pushed nets over the centre SRAM (151 shorts); cell padding made congestion worse and was dropped. `PNR_CORNERS` with all corners crashes STAMidPNR in this OpenROAD (STA-0103), so it is not used | Het |
| 17 Dec 2026 | Post-routing step `Project.FixViaNotches` (`librelane_plugin_via_notch.py`, `odb_via_notch.py`): squares off touching Via1/Via2 pads of the same net with a same-net patch | Where the router stacks a Via1 and a Via2, their Metal2 pads differ by 5 nm and KLayout's SG13CMOS5L deck flags M2.b; the router does not see it and the layout reproduces it every run, so the Tiny Tapeout precheck failed (GitHub CI run a9c56e8). Patches only via-pad pairs (squaring segments/patches too created new slivers). Verified: LVS clean, timing unchanged, precheck passes | Het |
| 17 Dec 2026 | I2C host program rewritten on absolute time (`waitt H`, H = clocks per half bit) | SCL period was set by instruction counts, so rates other than one were approximate; now 100 and 400 kHz are exact on the clock grid. Firmware only, no RTL change | Het |
| 17 Dec 2026 | SPI modes 1-3: `spi/host.tas` takes `CPOL`; new `spi/host_cpha1.tas` for CPHA = 1 | The standard asks for SPI modes 0-3; mode is chosen by program, not hardware. Firmware only | Het |
| 17 Dec 2026 | Python SDK in `sdk/` (package `tessera`): assembler and engine model moved from `model/`, programs from `programs/`; new whole-chip model, host API, transports, protocol drivers, independent decoders, CLI | One installable toolchain for users and tests; the tests import the same assembler, decoders and model. The chip model is checked against the RTL clock for clock (`test_model_vs_rtl`) so the SDK simulator is evidence, not a guess. LibreLane plugin helpers stay at the repo root because the gds action loads plugins from there and the SRAM plugin is upstream code | Het |
| 17 Dec 2026 | Seven protocols added as firmware only: I2C transactions with clock stretching, SPI target, JTAG, SWD, PS/2 device and host, CAN 2.0A frames with ACK, USB packets, 10BASE-T frames | Shows the main judging point (protocols the chip was not designed for) with no RTL change. Generic engines stay simple: JTAG/SWD programs only move bits, the TAP walks and SWD requests live in the SDK | Het |
| 17 Dec 2026 | Packet protocols (CAN TX, USB, 10BASE-T) are compiled into one program per packet (`tessera.frames`) | The host SPI link (~1400 clocks per word) is slower than USB or 10BASE-T and the FIFOs are 2 deep. The program loads the fields 32 bits at a time; the chip still does line coding, stuffing, CRC and bit timing. A 64-byte Ethernet frame uses about 130 of 256 instructions | Het |
| 17 Dec 2026 | USB EOP and 10BASE-T TP_IDL timed on the absolute timebase; the SDK computes the packet length in bit times (stuffing included) | The coder cannot make SE0 (both lines low); the engine switches the coder off at an exact time and drives SE0 from its own pins. Measured offsets (USB 1 clock, TP_IDL 12 clocks, CAN ACK sample 2 clocks, CAN RX ACK 9 clocks) are constants in the SDK, checked by the tests | Het |
| 17 Dec 2026 | Assembler: `wait` polarity may be an expression (e.g. `1 - CPOL`) | Needed for the SPI target's mode 0/2 program; encoding unchanged | Het |
