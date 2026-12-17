# Local LibreLane run, 15 Dec 2026 (LibreLane 3.1.0rc1, PDK ihp-sg13 e73adb40, sg13cmos5l, 8x4)

Status when this was captured: detailed routing in progress (iteration 0, 10%, 0 violations so far).

## Synthesis (SYNTH_STRATEGY AREA 0)
```
    42408  5.6E+05 cells
        4        -   RM_IHPSG13_1P_256x32_c2_bm_bist
   Area for cell type \RM_IHPSG13_1P_256x32_c2_bm_bist is unknown!
   Chip area for module '\tt_um_tessera_het': 560328.489000
```
## Pre-layout STA (ideal clocks, 60 MHz)
```
┏━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━┳━━━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━┳━━━━━━━━━━┓
┃                      ┃         ┃ ←         ┃          ┃           ┃ ←        ┃          ┃ ←         ┃ Setup    ┃ Setup     ┃ ←        ┃ Max Cap   ┃ Max Slew ┃
┃ Corner/Group         ┃ Hold WS ┃ Reg-to-R… ┃ Hold TNS ┃ Hold Vios ┃ Reg-to-… ┃ Setup WS ┃ Reg-to-R… ┃ TNS      ┃ Vios      ┃ Reg-to-… ┃ Vios      ┃ Vios     ┃
┡━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━╇━━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━╇━━━━━━━━━━┩
│ Overall              │ -0.6868 │ -0.6868   │ -169.28… │ 3863      │ 3863     │ -10.3283 │ -10.3283  │ -17557.… │ 3790      │ 2296     │ 77        │ 6169     │
│ nom_fast_1p32V_m40C  │ -0.4676 │ -0.4676   │ -169.28… │ 3536      │ 3536     │ 3.8149   │ 5.7078    │ 0.0000   │ 0         │ 0        │ 77        │ 1991     │
│ nom_slow_1p08V_125C  │ -0.6868 │ -0.6868   │ -55.2256 │ 160       │ 160      │ -10.3283 │ -10.3283  │ -17557.… │ 3020      │ 2273     │ 48        │ 6169     │
│ nom_typ_1p20V_25C    │ -0.5395 │ -0.5395   │ -48.2510 │ 167       │ 167      │ -0.5786  │ -0.5168   │ -408.92… │ 770       │ 23       │ 53        │ 3595     │
└──────────────────────┴─────────┴───────────┴──────────┴───────────┴──────────┴──────────┴───────────┴──────────┴───────────┴──────────┴───────────┴──────────┘
```
## After placement + clock-tree synthesis
```
timing__hold__ws__corner:nom_typ_1p20V_25C -0.474
timing__setup__ws__corner:nom_typ_1p20V_25C 2.014
```
## SRAM power (Project.ExtendPowerStripes)
```
eng\[0\].u_imem.sram: array-every-other: array L: 16 pair positions, 4 held by the grid, +4 pairs (0 positions blocked by pins / rails)
eng\[0\].u_imem.sram: array L: 8 pairs, band: 2 pairs, array R: 9 pairs; VPWR 19 / VGND 19 stripes for the 10 / 10 tile stripes crossing the macro
eng\[1\].u_imem.sram: array-every-other: array L: 16 pair positions, 4 held by the grid, +4 pairs (0 positions blocked by pins / rails)
eng\[1\].u_imem.sram: array L: 8 pairs, band: 2 pairs, array R: 7 pairs; VPWR 17 / VGND 17 stripes for the 9 / 9 tile stripes crossing the macro
eng\[2\].u_imem.sram: array-every-other: array L: 16 pair positions, 4 held by the grid, +4 pairs (0 positions blocked by pins / rails)
eng\[2\].u_imem.sram: array L: 8 pairs, band: 2 pairs, array R: 9 pairs; VPWR 19 / VGND 19 stripes for the 10 / 10 tile stripes crossing the macro
eng\[3\].u_imem.sram: array-every-other: array L: 16 pair positions, 4 held by the grid, +4 pairs (0 positions blocked by pins / rails)
eng\[3\].u_imem.sram: array L: 8 pairs, band: 2 pairs, array R: 7 pairs; VPWR 17 / VGND 17 stripes for the 9 / 9 tile stripes crossing the macro
eng\[0\].u_imem.sram: VPWR: 10 tile stripes replaced by 19 on the macro's tracks (3 via masters per rail crossing)
eng\[1\].u_imem.sram: VPWR: 9 tile stripes replaced by 17 on the macro's tracks (3 via masters per rail crossing)
```
## Global routing (before resizing to final)
```
[INFO GRT-0096] Final congestion report:
Layer         Resource        Demand        Usage (%)    Max H / Max V / Total Congestion
---------------------------------------------------------------------------------------
Metal1               0             0            0.00%             0 /  0 /  0
Metal2          160715        153277           95.37%             3 /  7 / 2851
Metal3          216936        243973          112.46%            18 /  2 / 37024
Metal4          142307        110732           77.81%             4 /  3 / 1916
---------------------------------------------------------------------------------------
  Total                                 53617   901948.45
```


## 16 Dec 2026: current design (3 engines, local read-back + timebase, OR-chained buses, SRAM keep-outs)

Global routing (step 40), final congestion:
```
Metal2  65.69%  overflow 0
Metal3  73.65%  overflow 33
Metal4  30.75%  overflow 0
```
Earlier runs for comparison: 4 engines 112.5% / ~41,800 overflow; 3 engines 78.7% / ~3,900;
local read-back + timebase 74.2% / ~1,400 (one net then detoured over an SRAM: the only residual
detailed-routing violations). Post-CTS timing (typical corner): setup +6.3 ns, hold +0.25 ns at 60 MHz.

## 16 Dec 2026: complete run, GDS through LVS and Tiny Tapeout precheck (run `wokwi_r2`)

Resumed from global routing with `RUN_POST_GRT_DESIGN_REPAIR` and `RUN_POST_GRT_RESIZER_TIMING` on.

| Check | Result |
|---|---|
| Detailed routing | 0 violations (307 → 52 → 42 → 0 by pass 3; 1h26m) |
| Antenna | 0 violating nets |
| LVS (netgen) | 0 errors, 0 device/net/pin differences |
| Tiny Tapeout precheck (KLayout SG13CMOS5L DRC, zero area, pin, boundary, layer, cell names) | all pass |
| Verilog syntax check | pass (run with the container's Yosys; `yowasp-yosys` not installed locally) |
| Utilisation | 55.9 % |

Post-route STA, worst setup slack (hold is positive in every corner: fast +0.05, typ +0.28, slow +0.64 ns):

| Corner | At 60 MHz (16.667 ns) | At 40 MHz (25 ns) | Max clock |
|---|---|---|---|
| fast 1.32 V −40 °C | +7.67 ns | +14.69 ns | 111 MHz |
| typical 1.20 V 25 °C | +2.97 ns | +11.30 ns | **73 MHz** |
| slow 1.08 V 125 °C | **−5.56 ns** | +2.77 ns | **45 MHz** |

Post-route repair moved the slow corner from −9.79 to −5.56 ns and typical from +0.15 to +2.97 ns.
The flow signs off setup in every corner, so the config now targets 40 MHz (`CLOCK_PERIOD` 25) and the
run completes with no errors. The critical path is a loop inside one engine: SRAM clock → instruction
out (5.5 ns slow) → decode / branch condition → next PC → SRAM address. SRAM-out → register paths are
nearly as long (−5.2 ns), so registering only the address would not close 60 MHz at the slow corner;
it would need a decode stage (2-stage pipeline, changes cycle timing). Max-slew/cap counts (16-116 /
28-30) are reported, not fatal, in the Tiny Tapeout IHP config.

IR-drop step disabled (`RUN_IRDROP_REPORT: false`): its VPWR connectivity check reports 47 "shorts"
where full-height VPWR stripes cross the gap between the SRAM's VDD! (lower) and VDDARRAY! (upper)
segments of the same column. The LEF draws that gap as a Metal4 obstruction; the SRAM GDS has no Metal4
there (checked with KLayout), both pins are VPWR, VGND checks clean, and LVS and KLayout DRC pass.
Raw report: `docs/reports/vpwr_check_2026-12-16.rpt`.


## 16-17 Dec 2026: 60 MHz at every corner (run `w60f`)

| Run | Change | Slow-corner setup at 60 MHz | Max clock slow / typ | Routing |
|---|---|---|---|---|
| wokwi_r2 | baseline (single-cycle fetch from SRAM) | −5.56 ns | 45 / 73 MHz | clean |
| w60 | instruction register (IR) pipeline, timing-driven placement | −3.11 ns | 51 / 81 MHz | clean |
| w60b | + per-engine pin sync, WAIT index pre-decode, resizer margins 4.0/3.5 | −2.22 ns | 53 / 84 MHz | clean |
| w60d | + opcode one-hot in IR, `MAX_TRANSITION_CONSTRAINT` 1.2 ns, margins 5.0/4.0 | −0.05 ns | 59.8 / 93 MHz | 151 shorts over centre SRAM |
| **w60f** | + fetch mux with stall on last select, margins 5.5/4.5, `GRT_ADJUSTMENT` 0.2 | **+0.77 ns** | **62.9 / 98 MHz** | **0 violations** |

w60f: hold +0.07 (fast) / +0.30 (typ) / +0.63 ns (slow); LVS clean; utilisation 59 %; global route
Metal3 70 % with overflow 63 (w60d: 79 % / 1720). Two nets were 14-21 % over the Metal3 antenna ratio;
re-run from antenna repair with `GRT_ANTENNA_REPAIR_MARGIN` 30 (result below).
Max-slew "violations" (1877 at slow) are against our own 1.2 ns limit, stricter than the library's;
they are reported, not fatal, in the Tiny Tapeout IHP config.

Dead ends, recorded so nobody repeats them: `PNR_CORNERS` with all three corners crashes STAMidPNR
(OpenROAD STA-0103, multi-scene); resizer margins 7.0/6.5 ran for hours for +0.4 ns; cell padding 2
lengthened wires and raised Metal3 overflow to 2338.

## 17 Dec 2026: antenna and precheck

- GitHub CI (commit a9c56e8, same config, full flow from scratch): setup +0.77 ns slow / +6.40 typ,
  hold +0.07/+0.30/+0.63 ns, 0 routing violations, **0 antenna violations** (DRT antenna repair
  6 iterations, margin 20 %), LVS clean, gate-level tests pass.
- Precheck failed on one KLayout M2.b at (1283.62, 592.8): a 5 nm step where a Via1 pad and a Via2
  pad of net `cfg_pin[2][0]` stack. Fixed by the post-routing step `Project.FixViaNotches`
  (819 same-net patches on stacked Via1/Via2 pads). Local re-run from that step: LVS 0, timing
  unchanged, **Tiny Tapeout precheck passed** (all checks, KLayout SG13CMOS5L DRC clean).

## 17 Dec 2026: GitHub CI all green (commit a196c7d)

Tiny Tapeout `gds` action, full flow from scratch on GitHub: **gds ✅, precheck ✅, gl_test ✅**
(`viewer` needs GitHub Pages enabled; not part of submission). Metrics: setup +0.77 ns slow
(62.9 MHz) / +6.40 typ / +8.71 fast; hold +0.07 / +0.30 / +0.63 ns; 0 routing violations;
0 antenna; LVS clean; utilisation 59.3 %.
