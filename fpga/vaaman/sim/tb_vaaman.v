// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
//
// Simulates the FPGA build (TESSERA_FPGA: block-RAM program memories) through the Vaaman top
// level, with the same signal names as test/tb.v so the cocotb host driver works unchanged.
// The PLL is modelled as locked once rst_n goes high.
`default_nettype none
`timescale 1ns / 1ps

module tb_vaaman ();
  reg clk;
  reg rst_n;
  reg ena;                // unused on the FPGA (the chip is always selected); kept for the host driver
  wire ena_unused = ena;
  reg [7:0] ui_in;
  reg [7:0] uio_in;
  wire [7:0] uo_out;
  wire [7:0] uio_out;
  wire [7:0] uio_oe;

  tessera_vaaman_top dut (
      .clk(clk), .pll_locked(rst_n), .rst_n_pin(rst_n),
      .ui_in(ui_in), .uo_out(uo_out), .uio_in(uio_in), .uio_out(uio_out), .uio_oe(uio_oe));
endmodule
