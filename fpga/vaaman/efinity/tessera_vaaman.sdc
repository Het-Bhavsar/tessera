# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
# Tessera on the Vaaman: one 60 MHz clock from PLL_BR2 (same period as the ASIC sign-off).
create_clock -period 16.667 -name clk [get_ports {clk}]

# Every chip input goes through the 2-flop synchronizer (src/sync2.v); no timing relation
# to clk is intended. Outputs are registered in the chip (uo_q, uio_out_q, uio_oe_q) except
# MISO, which the host samples a whole SCK period (>= 8 clocks) after it changes.
set_false_path -from [get_ports {ui_in[*] uio_in[*] rst_n_pin}]
set_false_path -to   [get_ports {uo_out[*] uio_out[*] uio_oe[*]}]
