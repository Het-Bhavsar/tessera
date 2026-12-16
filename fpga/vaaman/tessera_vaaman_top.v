/*
 * Copyright (c) 2026 Tessera authors
 * SPDX-License-Identifier: Apache-2.0
 *
 * Vaaman (Efinix Trion T120) wrapper: the same RTL as the ASIC, built with
 * `define TESSERA_FPGA (256-word program memories inferred as block RAM).
 *
 * On Trion, the PLL and bidirectional pins are set up in Efinity's Interface
 * Designer: the 60 MHz PLL output arrives here as `clk`, and each uio pin is a
 * GPIO block in "inout" mode whose IN / OUT / OE signals connect to
 * uio_in / uio_out / uio_oe below. Pin assignments: see README.md (TODO: fill
 * from the Vaaman schematic; nothing here guesses package pins).
 */

`default_nettype none

module tessera_vaaman_top (
    input  wire       clk,        // 60 MHz from the Trion PLL (Interface Designer)
    input  wire       pll_locked,
    input  wire       btn_rst_n,  // board reset button, active low
    input  wire [7:0] ui_in,      // ui[0] SCK, ui[1] CS_N, ui[2] MOSI from the Pico 2
    output wire [7:0] uo_out,     // uo[0] MISO to the Pico 2
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe
);

  // synchronous reset release once the PLL is locked
  reg [3:0] rst_sr = 4'd0;
  always @(posedge clk) rst_sr <= {rst_sr[2:0], btn_rst_n & pll_locked};
  wire rst_n = rst_sr[3];

  tt_um_tessera_het u_tessera (
      .ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in), .uio_out(uio_out), .uio_oe(uio_oe),
      .ena(1'b1), .clk(clk), .rst_n(rst_n));

endmodule
