# Static IR drop

Made with `PDK_ROOT=... flow/irdrop.sh runs/wokwi` on the `GDS_logs` artifact of a CI run
(LibreLane 3.1.0rc1 container, OpenROAD PDNSim, IHP PDK e73adb4). Inputs: final DEF, extracted
SPEF, the corner's standard-cell and SRAM liberty files.

**ISA v1 layout, commit `bd39b2a`** (CI run 50942193142, 22 Dec 2026):

| Corner | Supply | Total power | Worst VPWR drop | Worst VGND bounce |
|---|---|---|---|---|
| typical, 25 °C | 1.20 V | 23.0 mW | 0.27 mV (0.02 %) | 0.20 mV |
| fast, −40 °C | 1.32 V | 28.8 mW | 0.31 mV (0.02 %) | 0.22 mV |
| slow, 125 °C | 1.08 V | 18.4 mW | 0.24 mV (0.02 %) | 0.17 mV |

**ISA v0 layout, commit `d15e68f`** (CI run 50731025964, 21 Dec 2026):

| Corner | Supply | Total power | Worst VPWR drop | Worst VGND bounce | Lowest supply at any cell |
|---|---|---|---|---|---|
| typical, 25 °C | 1.20 V | 23.1 mW | 0.22 mV (0.02 %) | 0.24 mV | 1.199779 V |
| fast, −40 °C | 1.32 V | 28.8 mW | 0.25 mV (0.02 %) | 0.27 mV | 1.319748 V |
| slow, 125 °C | 1.08 V | 18.5 mW | 0.19 mV (0.02 %) | 0.21 mV | 1.079807 V |

Earlier layouts: commit `6cad7e8` (CI run 50459668505) 0.23 mV worst VPWR drop, 0.30 mV worst VGND
bounce, 24.1 mW at the fast corner; commit `0ce5826` 0.24 mV and 0.29 mV. The power rose with the
deeper receive buffer and the quad host link (several hundred more flip-flops on the clock; 4,043 in this netlist).

PDNSim also checks connectivity: **every shape on VPWR and on VGND is connected** (PSM-0040), so
the 13,060 "power grid violations" in the CI metrics (counted at PDN generation, before
ExtendPowerStripes powers the SRAMs) do not describe the final layout.

What these numbers assume, so they are not over-read:
- **Static, vectorless.** Average current from OpenSTA's default activity (inputs toggle with
  probability 0.1 per clock, the clock every cycle). Peak (dynamic) droop is not analysed.
- **Ideal supply at the tile's power stripes.** PDNSim's default sources sit on the top-level
  stripes, which Tiny Tapeout's chip grid feeds along their whole length. Drop in the chip-level grid,
  pads and package is outside this analysis.
- **One change to the inputs.** The IHP 256×32 SRAM LEF has a Metal4 obstruction strip
  (y 39.085–45.205 µm) bridging each power column between its VDD! and VDDARRAY! pin segments.
  The macro GDS has no Metal4 there ([vpwr_check_2026-12-16.rpt](vpwr_check_2026-12-16.rpt)) and
  both pins are VPWR by design, but PDNSim reads the VPWR stripes over it as shorts and stops
  (PSM-0069). The script analyses with a LEF copy without those strips; the layout is unchanged.
