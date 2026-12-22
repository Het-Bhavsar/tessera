# Architecture

Tessera is three small protocol engines that share 24 pins, a 32-bit timebase and 8 event lines,
loaded and fed by a host over SPI. Every layer of a wire protocol is programmable: **when** a bit
moves (absolute-time waits), **what it looks like** on the wire (a table-driven line coder and
decoder), **whether the frame is intact** (a parameterised CRC unit) and **what the bits mean**
(firmware). Instruction set and register map: [isa.md](isa.md). Why each choice was made:
[decisions.md](decisions.md).

![Block diagram](images/architecture.png)

## Blocks (all in `src/`, all tested to gate level)

| Block | File | What it does |
|---|---|---|
| Top level | `tt_um_tessera_het.v` | Register file, program loader, 24-pin crossbar (registered both ways), event fabric, CAPS/VERSION |
| Input synchronisers | `sync2.v` | Two flops on every pin and on the host SPI lines before any logic reads them |
| Timebase | `timebase.v` | 32-bit clock counter shared by every engine (wraps every ~71.6 s at 60 MHz) |
| Host port | `host_spi.v` | SPI target, mode 0, SCK up to clk/8; 40-bit frames; returns a FIFO status byte in every frame and gates each push/pop on it (v2, 18 Dec); optional quad mode, 4 lanes each way, 10 SCK periods per frame (VERSION 5, 20 Dec) |
| Engine × 3 (`NENG`) | `engine.v` | One 32-bit instruction per clock (jumps 2, loads and stores 3), X/Y/ISR/OSR/T registers, side-set and delay, 2-word TX FIFO and an RX FIFO of 16 words on engine 0, 4 on engines 1-2 (since 21 Dec), absolute-time `waitt`, edge `stamp` |
| Program and data memory | `imem.v`, `sram_bb.v` | One IHP 256 × 32 SRAM per engine, one port, byte writes; its output goes only into the instruction register, which also holds a loaded word for one clock |
| Engine links | `tt_um_tessera_het.v` | A small mover that carries words from one engine's RX FIFO to another's TX FIFO (LINK register), using the read-back bus and the host port's data register when the host does not |
| Line coder | `linecoder.v` | Each data bit becomes 1-4 chips from a 16-bit table indexed by {previous bit, bit}; absolute or toggle mode; idle level; differential pair; bit stuffing after N ones (USB, HDLC) or N equal bits (CAN) |
| Line decoder | `linedec.v` | The same table read backwards: clock recovery (chip phase restarts on every edge), destuffing, end of frame, error flags, CRC tap |
| CRC unit | `crc_unit.v` | Width 1-32, any polynomial, init, reflected output, xor-out; fed by the engine or tapped from the coder/decoder (data bits only, never stuff bits) |
| FIFO | `fifo.v` | 2 entries (parameter), first-word fall-through |

## How a bit gets to a pin

1. The host pushes a 32-bit word into an engine's TX FIFO (one SPI frame).
2. The engine's program pulls it into OSR and either drives pins directly (`out pins`, `set pins`,
   side-set) or hands bits to the line coder (`out line, n`).
3. Timing comes from `waitt`: the engine stalls until the timebase passes T, then adds the step to T.
   The next pin change happens one clock later, so edges sit on an exact grid whatever path the code
   took. `jmp` costs 2 clocks taken or not, so timing never depends on data.
4. The line coder turns each bit into chips (`LC_DIV` clocks each) from its table, stuffs bits if
   asked, taps the data bits into the CRC unit, and drives its pin.
5. Pins leave through the registered crossbar: an engine drives only the pins in its PINMASK; pins in
   ODMASK are open drain (drive low, release for 1).

Receiving is the same path reversed: pins → `sync2` → crossbar → `in pins` / `wait` / `stamp`, or the
line decoder → `in line, n` → ISR → RX FIFO → host.

## Pins

24 pins as one vector: 0-7 `ui_in`, 8-15 `uo_out`, 16-23 `uio` (bidirectional, output enable per pin).
The host port uses `ui[0]` SCK, `ui[1]` CS_N, `ui[2]` MOSI and `uo[0]` MISO; every other pin is free for
protocols. Pin groups are a base and a count and do not wrap past pin 23.

## Physical design (CI layout, commit `bd39b2a`)

| | |
|---|---|
| Die | 8 × 4 Tiny Tapeout tiles, 1724.16 × 710.64 µm, IHP SG13CMOS5L |
| Standard cells | 0.690 mm², 69.4 % utilization (synthesis for area: `SYNTH_STRATEGY AREA 0`) |
| SRAM | 3 × 256 × 32 IHP macros, 0.148 mm², along the bottom edge |
| Timing | 60 MHz signed off at every corner: 62.5 MHz worst (1.08 V, 125 °C), 100.1 MHz typical, 151.1 MHz fast |
| Sign-off | 0 DRC, LVS clean, 0 antenna violations, Tiny Tapeout precheck passes; gate-level tests on this netlist are running (ISA v0's passed) |
| IR drop | 0.31 mV worst (static, vectorless): [reports/irdrop.md](reports/irdrop.md) |

![Placement by block](images/floorplan.png)

Where the area goes (placed logic cells, assigned to blocks from the net names of the final netlist;
fillers, taps and decaps excluded; borders between blocks approximate):

| Block | Cells | Share |
|---|---|---|
| Engine cores (fetch, registers, ALU, shifters, timers), 3 engines | 26,196 | 51.8 % |
| Shared: configuration registers, pin crossbar, events, read-back | 9,604 | 19.0 % |
| Line coders + decoders, 3 engines | 3,057 | 6.0 % |
| FIFOs, 3 engines (RX: 16 words on engine 0, 4 on engines 1-2) | 7,907 | 15.6 % |
| CRC units, 3 engines | 2,376 | 4.7 % |
| Host SPI (one lane and quad) | 729 | 1.4 % |
| Clock tree | 670 | 1.3 % |

**The two blocks that make line coding and integrity programmable cost 11 % of the logic.**

Why three engines and 68.8 % utilization, not four: a four-engine build synthesised to 0.56 mm² of
cells, but Tiny Tapeout tiles route signals on Metal1-4 only and global routing reached 112 % on
Metal3 with four engines. Three engines with OR-chained read-back and pin buses routed with 0
violations and left the timing margin that 60 MHz at 1.08 V / 125 °C needed. Measurements of each
step: [writeup.md §5](writeup.md#5-physical-design) and [decisions.md](decisions.md).

## Timing budget at 60 MHz (16.67 ns)

Pad round trip is an estimate (~10 ns; no CMOS5L silicon yet), so the crossbar registers pins in both
directions and internal logic owns the whole cycle. The SRAM's 5.5 ns clock-to-output (slow corner)
feeds only the instruction register; opcode and wait-source decode are precomputed into it, and the
jump conditions on X and Y are flags written with the registers, so no path goes from memory through
a 32-bit compare back to the memory address.
