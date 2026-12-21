/*
 * Copyright (c) 2026 Tessera authors
 * SPDX-License-Identifier: Apache-2.0
 *
 * Two-flop synchronizer for asynchronous inputs (every pin from the outside
 * world goes through one of these before any logic reads it).
 */

`default_nettype none

module sync2 #(
    parameter integer WIDTH = 1,
    parameter [WIDTH-1:0] RST_VAL = {WIDTH{1'b0}}   // value held during reset (an active-low select idles at 1)
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire [WIDTH-1:0] d_async,
    output wire [WIDTH-1:0] q,
    output wire [WIDTH-1:0] q1      // first stage: engines re-register it locally (same value as q)
);

  reg [WIDTH-1:0] s1;
  reg [WIDTH-1:0] s2;

  always @(posedge clk) begin
    if (!rst_n) begin
      s1 <= RST_VAL;
      s2 <= RST_VAL;
    end else begin
      s1 <= d_async;
      s2 <= s1;
    end
  end

  assign q  = s2;
  assign q1 = s1;

endmodule
