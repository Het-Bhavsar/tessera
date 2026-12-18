/*
 * Copyright (c) 2026 Tessera authors
 * SPDX-License-Identifier: Apache-2.0
 *
 * Vicharak Vaaman (Efinix Trion T120F324) top level: the same RTL as the ASIC, built with
 * `define TESSERA_FPGA (rtl/fpga_defines.v, listed first in the project) so each engine's
 * 256-word program memory is inferred as block RAM instead of the IHP SRAM macro.
 *
 * On Trion the periphery is configured in Efinity's Interface Designer (efinity/gen_interface.py
 * builds it from pins.csv): the 10 MHz board oscillator on GPIOR_188 feeds PLL_BR2, whose
 * 60 MHz output arrives here as `clk`; every uio pin is an inout GPIO whose IN / OUT / OE
 * signals are uio_in / uio_out / uio_oe; rst_n_pin has a weak pull-up (the Pico 2 may drive it).
 */

`default_nettype none

module tessera_vaaman_top (
    input  wire       clk,         // 60 MHz from PLL_BR2
    input  wire       pll_locked,
    input  wire       rst_n_pin,   // from the Pico 2 (GP20), weak pull-up; low = reset
    input  wire [7:0] ui_in,       // ui[0] SCK, ui[1] CS_N, ui[2] MOSI from the Pico 2
    output wire [7:0] uo_out,      // uo[0] MISO to the Pico 2; uo[7:4] also light the board LEDs
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe
);

  // Reset: asynchronous assert from the pin or PLL lock loss, synchronous release after 4 clocks
  // (the chip's own reset is synchronous, so it sees a clean multi-cycle pulse).
  reg [3:0] rst_sr = 4'd0;
  wire      rst_req_n = rst_n_pin & pll_locked;
  always @(posedge clk or negedge rst_req_n) begin
    if (!rst_req_n) rst_sr <= 4'd0;
    else            rst_sr <= {rst_sr[2:0], 1'b1};
  end
  wire rst_n = rst_sr[3];

  tt_um_tessera_het u_tessera (
      .ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in), .uio_out(uio_out), .uio_oe(uio_oe),
      .ena(1'b1), .clk(clk), .rst_n(rst_n));

endmodule
