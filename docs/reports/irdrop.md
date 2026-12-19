# Static IR drop

Made with `PDK_ROOT=... flow/irdrop.sh runs/wokwi` on the `GDS_logs` artifact of a CI run
(LibreLane 3.1.0rc1 container, OpenROAD PDNSim, IHP PDK e73adb4). Inputs: final DEF, extracted
SPEF, the corner's standard-cell and SRAM liberty files.

**Current layout, commit `6cad7e8`** (CI run 50459668505):

| Corner | Supply | Total power | Worst VPWR drop | Worst VGND bounce | Lowest SRAM supply pin |
|---|---|---|---|---|---|
| typical, 25 °C | 1.20 V | 19.3 mW | 0.20 mV (0.02 %) | 0.26 mV | 1.199818 V |
| fast, −40 °C | 1.32 V | 24.1 mW | 0.23 mV (0.02 %) | 0.30 mV | 1.319795 V |
| slow, 125 °C | 1.08 V | 15.5 mW | 0.18 mV (0.02 %) | 0.23 mV | 1.079839 V |

Previous layout, commit `0ce5826` (CI run 50272626627): 0.24 mV worst VPWR drop, 0.29 mV worst
VGND bounce (fast corner), same power.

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
