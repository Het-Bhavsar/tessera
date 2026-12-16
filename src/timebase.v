/*
 * Copyright (c) 2026 Tessera authors
 * SPDX-License-Identifier: Apache-2.0
 *
 * Global 32-bit cycle counter. Every engine, capture and absolute-time
 * instruction will compare against this value. Wraps every 2^32 clocks
 * (about 71.6 s at 60 MHz).
 */

`default_nettype none

module timebase (
    input  wire        clk,
    input  wire        rst_n,
    output reg  [31:0] now
);

  always @(posedge clk) begin
    if (!rst_n) now <= 32'd0;
    else        now <= now + 32'd1;
  end

endmodule
