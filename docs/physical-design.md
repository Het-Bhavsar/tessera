# Physical design

The short version is in the [write-up](writeup.md). Where the area goes: [architecture.md](architecture.md). Every
decision with its date: [decisions.md](decisions.md).

![Routed layout](images/layout.jpg)

Hardened by Tiny Tapeout's GitHub action (LibreLane 3.1.0rc1). What it took, each step measured:

1. **Fit.** Timing-driven synthesis produced 1.02 mm² of cells, a third of it buffers: it does not
   fit beside the SRAMs. Area-driven synthesis (`AREA 0`) gave 0.56 mm² for four engines.
2. **Routability.** Tiles route signals on Metal1-4 only; with four engines global routing reached
   112 % on Metal3. Pin groups without wrap-around, two shared shifters instead of six (proved
   equivalent by the lockstep test), three engines, and read-back and pin buses as OR-chains
   (engine 2 → 1 → 0 → pads) brought Metal3 to 73.7 % and detailed routing to 0 violations.
3. **SRAM power.** The SRAMs are powered by Tiny Tapeout's ExtendPowerStripes step; a post-route fix
   squares off 5 nm Via1/Via2 pad notches that the router leaves and KLayout DRC rejects.
4. **60 MHz at 1.08 V, 125 °C.** The first layout ran 73 MHz typical but 45 MHz at the slow corner:
   the SRAM's 5.5 ns clock-to-output sat on every path. An instruction register (jumps cost 2 clocks,
   still data-independent), pre-decoded opcodes, per-engine pin synchronisers, a 1.2 ns transition
   limit, resizer margins and jump-condition flags written with X/Y (13 logic levels off the fetch
   path) closed it.
5. **Signal edges inside the library's range.** Timing passed, but 1,705 pins switched slower than the
   1.2 ns limit at the slow corner, so their delays were extrapolated. Repairing 40 % (slew) and 30 %
   (capacitance) below the limits, because the router's parasitic estimates are optimistic, cut that to
   740 (worst 4.2 → 3.1 ns) and raised the slow corner to 62.8 MHz for +0.6 % cell area.
6. **A deeper receive buffer without losing 60 MHz.** Sixteen-word RX FIFOs on all three engines
   took the die to 74 % and four layouts in a row failed: the reset tree (fixed with a registered
   reset), the waitt compare (now a flag written with T), the FIFO's data input fanning out to 512
   flops (now one landing register, proved invisible), then placement itself. Engine 0 keeps 16
   words, engines 1 and 2 have 4, and the layout closes at 68.8 % ([decisions](decisions.md), 20-21 Dec).

![Timing closure](images/timing_closure.png)

| Sign-off (CI, commit `bd39b2a`, run 50942193142) | Result |
|---|---|
| Setup, every corner | 62.5 MHz at 1.08 V / 125 °C (+0.66 ns), 100.1 MHz typical, 151.1 MHz fast |
| Hold | positive at every corner |
| DRC, LVS, antenna | 0, clean, 0 |
| Tiny Tapeout precheck | pass |
| Gate-level tests on the routed netlist | 65 pass, 0 fail, 1 skipped (the lockstep test needs internal signals, so it is RTL-only) |
| Static IR drop (OpenROAD PDNSim, 3 corners) | 0.31 mV worst; every VPWR and VGND shape connected ([report](reports/irdrop.md)) |
| Max transition / capacitance / fanout (slow corner) | 1,654 / 19 / 17 over the limits (ISA v0's layout had 836 / 6 / 30, the first 60 MHz layout had 1,705 / 7 / 38; see point 5) |

![Placement by block](images/floorplan.png)

**Use of the area.** Standard cells cover 0.690 mm² (69.4 % utilization) plus 0.148 mm² of SRAM. The
placer kept each engine in its own region. The blocks that make line coding and integrity programmable,
the line coders and decoders and the CRC units, are 10 % of the placed logic; the engine cores 56 %;
the FIFOs 15 %, most of it engine 0's 16-word receive buffer.
Three engines instead of four is the routing limit above, not spare area: the four-engine build did
not route on Metal1-4.

## What data memory and links cost (ISA v1)

**Memory and self-configuration (ISA v1, 22 Dec).** The first design could send and receive but not
remember: an engine's SRAM held only instructions. `ld`/`st` make the same 1 KB data memory as well, with
no extra SRAM and no new path into execute logic (a loaded word goes through the instruction register, so
the SRAM's 5.5 ns still ends in a flop). `st cfg.NAME` lets a program rewrite its own bit rate, line code,
CRC and pins; engine links carry words between engines with no host. It costs 4.0 % more synthesized cell
area after removing duplicated registers. The first
layouts missed 60 MHz at the slow corner (52.2 MHz): one instruction bit was decoded through two weak
gates on long wires. Decoding the source and destination fields one clock earlier fixed it without
changing any behaviour; the table above is the sign-off of that layout.
