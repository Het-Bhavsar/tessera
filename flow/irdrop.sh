#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# Static IR drop of a hardened run, per corner, in the LibreLane container CI uses.
#   flow/irdrop.sh <LibreLane run dir, e.g. runs/wokwi> [out dir]
# Needs docker, ghcr.io/librelane/librelane:3.1.0rc1 and the IHP PDK (PDK_ROOT, ciel layout).
#
# One change to the inputs, for the analysis only: the IHP 256x32 SRAM LEF has a Metal4
# obstruction strip (y 39.085-45.205 um, 32 per macro) bridging each power column between its
# VDD! and VDDARRAY! pin segments. The macro GDS has no Metal4 there (checked with KLayout:
# docs/reports/vpwr_check_2026-12-16.rpt) and both pins are VPWR by design, but PDNSim reads the
# VPWR stripes over it as shorts and stops (PSM-0069). The patched LEF copy drops those strips.
set -euo pipefail
RUN=$(realpath "$1"); OUT=$(realpath -m "${2:-irdrop}"); mkdir -p "$OUT"
HERE=$(cd "$(dirname "$0")" && pwd)
PDK=${PDK_ROOT:?set PDK_ROOT}/ciel/ihp-sg13/versions/e73adb4045731ddec21634146d536380057f6a26/ihp-sg13cmos5l
[ -d "$PDK" ] || PDK=$PDK_ROOT/ihp-sg13cmos5l
SRAM=RM_IHPSG13_1P_256x32_c2_bm_bist
grep -v -E "RECT [0-9.]+ 39\.085 [0-9.]+ 45\.205 ;" "$PDK/libs.ref/sg13cmos5l_sram/lef/$SRAM.lef" > "$OUT/$SRAM.patched.lef"
F=$RUN/final
for corner in typ_1p20V_25C:1.20:typ_1p20V_25C fast_1p32V_m40C:1.32:fast_1p32V_m55C slow_1p08V_125C:1.08:slow_1p08V_125C; do
  IFS=: read -r c vdd sramc <<<"$corner"
  mkdir -p "$OUT/$c"
  docker run --rm -v "$PDK:$PDK" -v "$RUN:$RUN" -v "$OUT:$OUT" -v "$HERE:/flow" \
    -e TECH_LEF="$PDK/libs.ref/sg13cmos5l_stdcell/lef/sg13cmos5l_tech.lef" \
    -e CELL_LEF="$PDK/libs.ref/sg13cmos5l_stdcell/lef/sg13cmos5l_stdcell.lef" \
    -e SRAM_LEF="$OUT/$SRAM.patched.lef" -e DEF="$F/def/tt_um_tessera_het.def" \
    -e LIBS="$PDK/libs.ref/sg13cmos5l_stdcell/lib/sg13cmos5l_stdcell_$c.lib $PDK/libs.ref/sg13cmos5l_sram/lib/${SRAM}_$sramc.lib" \
    -e SDC="$F/sdc/tt_um_tessera_het.sdc" -e SPEF="$F/spef/nom/tt_um_tessera_het.nom.spef" \
    -e VDD="$vdd" -e OUT="$OUT/$c" \
    ghcr.io/librelane/librelane:3.1.0rc1 openroad -exit /flow/irdrop.tcl > "$OUT/$c/openroad.log" 2>&1
  echo "== $c (VDD $vdd V)"; grep -E "Worstcase|Average|Percentage|Total Power|^Total" "$OUT/$c/openroad.log" "$OUT/$c/power.rpt" | sed "s|$OUT/||"
done
