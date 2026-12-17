# SRAM integration (IHP RM_IHPSG13_1P_256x32_c2_bm_bist)

Source of this recipe: the Tiny Tapeout [ttihp-cmos5l-sram-example](https://github.com/TinyTapeout/ttihp-cmos5l-sram-example)
(commit 15ac9bc), which uses the 256×16 macro. **Status 18 Dec 2026: three macros (one per engine) placed, powered and routed in GitHub CI; LVS clean, Tiny Tapeout precheck passes, gate-level tests pass on the routed netlist (config in `src/config.json`). Not proven in silicon.** The design was cut from four engines to three on 15-16 Dec (area); sections below that mention four macros are the original plan, kept for the record.

## Facts

- Macro 256×32: 416.64 × 118.78 µm (256×16: 236.8 × 118.78 µm). Three 256×32 ≈ 0.148 mm² (the first plan had four, ≈ 0.198 mm²).
- Ports: `A_CLK, A_MEN, A_WEN, A_REN, A_ADDR[7:0], A_DIN[31:0], A_DLY, A_DOUT[31:0], A_BM[31:0]` plus BIST ports.
- Supplies `VDD!`, `VDDARRAY!`, `VSS!` are vertical Metal4 columns at 11.24 µm pitch.
- Tile PDN on CMOS5L is vertical Metal4 only; the `Project.ExtendPowerStripes` step powers the macro.

## Steps

1. Already in this repo: `librelane_plugin_sram_pdn.py`, `odb_stripes.py` (root), behavioural models in `test/sram_model/`.
2. `src/pdn_cfg.tcl` (the PDN script with the SRAM hooks) is already in place; add a blackbox `src/sram_bb.v` for the 256×32 port list.
3. In `src/config.json` add, from the example: `meta.substituting_steps` (`+OpenROAD.GeneratePDN` → `Project.ExtendPowerStripes`),
   `MACROS` (gds/lef/lib from `pdk_dir::libs.ref/sg13cmos5l_sram/...`, 256x32 names), `PDN_MACRO_CONNECTIONS`
   (two lines per instance: `VDD!` and `VDDARRAY!`), `PDN_CFG`, `EXTEND_STRIPES_SRAM_ARRAY_EVERY_OTHER`,
   `ERROR_ON_PDN_VIOLATIONS 0`, `RUN_MAGIC_DRC 0`, `ERROR_ON_ILLEGAL_OVERLAPS 0`, and
   `FP_PDN_VPITCH 44.96`, `FP_PDN_VWIDTH 2.1`, `FP_PDN_VSPACING 3.52`, `FP_PDN_VOFFSET 6.15`.
4. RTL: tie `A_DLY` high, tie off BIST ports, drive every macro input from a flop. The instance name in
   `MACROS` must be the hierarchical name after flattening (e.g. `eng0.imem.sram`).
5. Placement: orientation `N` or `FS` only; x = 3.36 + n × 11.24 µm; stacked macros must share the same x.
6. Test: add `SRAM_MODEL` / `COMPILE_ARGS` lines from the example's `test/Makefile`.
7. After hardening, check: the extendpowerstripes step log lists stripes on each macro; LVS matches;
   `irdrop.rpt` says all VPWR/VGND shapes are connected.

## Candidate placement (first plan, four macros; superseded)

Die: 1724.16 × 710.64 µm (TinyTapeout/tt-support-tools, `tech/ihp-sg13cmos5l/tile_sizes.yaml`, 8x4).

One row of four macros along the bottom edge, orientation `FS` (pins up, facing the logic), y = 3.78,
x on the 3.36 + n × 11.24 grid with each macro clear of the previous one (416.64 µm wide):

| Instance | n | x (µm) | right edge (µm) |
|---|---|---|---|
| `eng[0].u_imem.sram` | 0 | 3.36 | 420.00 |
| `eng[1].u_imem.sram` | 38 | 430.48 | 847.12 |
| `eng[2].u_imem.sram` | 76 | 857.60 | 1274.24 |
| `eng[3].u_imem.sram` | 114 | 1284.72 | 1701.36 |

That leaves ~588 µm of height above the macros for logic. **Final placement (in the flow):** three
macros at x = 3.36, 655.28 and 1284.72 µm, y = 3.78, orientation `FS` (`src/config.json`, `MACROS`). The hierarchical instance names after
flattening must be checked in the synthesis log of the first run before writing `MACROS`.

## Order of work

Week 1: one macro, hardened, LVS + IR clean. Then four. Fallback if it fails by 28 Dec: 64×32 flop memories per engine.
