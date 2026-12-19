# SPDX-License-Identifier: Apache-2.0
# Static IR-drop analysis of the routed design with OpenROAD PDNSim (psm). Run through
# flow/irdrop.sh, which sets: TECH_LEF, CELL_LEF, SRAM_LEF (patched copy), DEF, LIBS, SDC, SPEF,
# VDD, OUT.
read_lef $::env(TECH_LEF)
read_lef $::env(CELL_LEF)
read_lef $::env(SRAM_LEF)
read_def $::env(DEF)
foreach lib $::env(LIBS) { read_liberty $lib }
read_sdc $::env(SDC)
read_spef $::env(SPEF)
set_propagated_clock [all_clocks]
# Activity: OpenSTA's vectorless default (each input toggles with probability 0.1 per clock,
# propagated through the logic); the clock toggles every cycle.
report_power > $::env(OUT)/power.rpt
set_pdnsim_net_voltage -net VPWR -voltage $::env(VDD)
set_pdnsim_net_voltage -net VGND -voltage 0
foreach net {VPWR VGND} {
    analyze_power_grid -net $net -voltage_file $::env(OUT)/$net.csv -error_file $::env(OUT)/$net.errors
}
