# Architecture (v0)

Blocks marked **[done]** are in `src/` and tested in RTL simulation. Others are planned.

```
             host SPI ──► register file ──► program loader ─┐
                │                                           ▼
 ui/uio ─► sync2 + glitch filter ─► 24-pin crossbar ◄─► 3 × engine ◄─► SRAM 256×32 each
                                         ▲     │           │  ▲
                         drive-vs-sense ─┘     ▼           ▼  │
                                      line coder (table)   ISR/OSR + FIFOs ◄─► host
                                      CRC (1–32 bit)       event fabric (8 lines)
                                      DPLL clock recovery  global timebase [done]
```

## Blocks

| Block | Purpose | Notes |
|---|---|---|
| sync2 **[done]** | 2-flop synchronizer on every input | Adds 2 cycles of input latency (documented in timing budget) |
| timebase **[done]** | 32-bit cycle counter shared by all engines | Wraps every ~71.6 s at 60 MHz |
| host_spi **[done]** | Register access from the Pico 2 | v2: mode 0, SCK ≤ clk/8, 40-bit frames, FIFO status byte in every frame (docs/isa.md) |
| Engine ×3 **[done]** (NENG parameter) | 1 instruction/clock, delay + side-set, WAITT absolute time, STAMP | 16-word flop memory by default; 256-word IHP SRAM with `TESSERA_IHP_SRAM` |
| ISR / OSR + FIFOs **[done]** | Shift registers, autopush/autopull, 2-deep FIFOs each way | Depth is a parameter |
| Absolute-time I/O **[done]** | `WAITT` until timebase ≥ T; `STAMP` captures edge time | Timing independent of code path |
| Line coder **[done, TX]** | Table-driven encoder: NRZ, NRZI, Manchester, diff-Manchester, biphase-mark, Miller | New codings = new table. RX decode: firmware for now |
| Bit stuffer **[done, TX]** | Insert after N ones (USB, HDLC) or N equal bits (CAN) | N programmable; destuffing on RX is planned |
| CRC **[done]** | Polynomial, width (1–32), init, reflect, xor-out all programmable | From OUT or tapped from the line coder (data bits only) |
| Line decoder **[done]** | Clock recovery (edge-resynchronized chip phase), table decode, destuffing, CRC tap, end-of-frame | Same table as TX; tested at ±0.5% clock error |
| Pin ownership **[done]** | Per-engine PINMASK over 24 pins; open-drain mask | Collision detect is firmware (drive vs `jmp pin`) for now |
| Event fabric **[done]** | 8 lines engines set/clear/wait on | Cross-engine sync |

## Area and timing from the real flow (LibreLane 3.1.0rc1, sg13cmos5l, 15 Dec 2026)

| Synthesis strategy (4-engine build) | Std-cell area | + 4 SRAMs | Pre-layout setup WS (slow corner) |
|---|---|---|---|
| DELAY 4 (default) | 1.02 mm² (0.36 mm² of buffers) | 1.22 mm²: does not fit | +2.44 ns |
| **AREA 0 (chosen)** | **0.56 mm²** | 0.76 mm² of 1.225 mm² | after placement + CTS, typical corner: +2.01 ns |

## Early estimate (Yosys 0.33 + IHP sg13g2 cells, before the real flow)

The 8x4 die is 1724.16 × 710.64 µm = 1.225 mm² (from TinyTapeout/tt-support-tools `tech/ihp-sg13cmos5l/tile_sizes.yaml`).

| Build | Std-cell area | SRAM macros | Total vs die |
|---|---|---|---|
| Flop program memory, 32 words/engine (first try) | 0.93 mm² | — | too big |
| Flop program memory, 16 words/engine (default now) | 0.70 mm² | — | ~57% |
| IHP SRAM, 256 words/engine (4 engines) | ~0.53 mm² | 4 × 0.0495 = 0.198 mm² | ~60% |
| **Built (3 engines; LibreLane metrics from CI, commit 0c990ba)** | 0.568 mm² | 3 × 0.0495 = 0.148 mm² | 59.3 % utilization |

Per engine after area work: engine logic 65k µm², CRC 10k, line coder 10k, FIFOs 2 × 4k.
Worst-corner (1.08 V, 125 °C) gate delay from ABC: 9.8 ns, no wire delay. Budget 16.67 ns.
These are synthesis estimates only; placement, routing and real STA happen in the GDS action.

## Timing budget at 60 MHz (16.67 ns)

Pad round trip is estimated ~10 ns (no CMOS5L silicon yet), so pin outputs and inputs are registered
at the crossbar and the internal logic owns the full cycle. Target ≤ 14 ns logic per stage.
