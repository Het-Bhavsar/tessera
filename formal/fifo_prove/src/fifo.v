/*
 * Copyright (c) 2026 Tessera authors
 * SPDX-License-Identifier: Apache-2.0
 *
 * Synchronous FIFO, 2**AW entries. Push when full and pop when empty are ignored.
 * dout shows the head entry (first-word fall-through).
 */

`default_nettype none

module fifo #(
    parameter WIDTH = 32,
    parameter AW    = 2
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire             push,
    input  wire [WIDTH-1:0] din,
    input  wire             pop,
    output wire [WIDTH-1:0] dout,
    output wire             full,
    output wire             empty,
    output reg  [AW:0]      count
);

  localparam DEPTH = 1 << AW;

  reg [WIDTH-1:0] mem [0:DEPTH-1];
  reg [AW-1:0]    rptr;
  reg [AW-1:0]    wptr;

  assign full  = (count == DEPTH[AW:0]);
  assign empty = (count == {(AW+1){1'b0}});
  assign dout  = mem[rptr];

  wire do_push = push & ~full;
  wire do_pop  = pop & ~empty;

  integer i;
  always @(posedge clk) begin
    if (!rst_n) begin
      rptr  <= {AW{1'b0}};
      wptr  <= {AW{1'b0}};
      count <= {(AW+1){1'b0}};
      for (i = 0; i < DEPTH; i = i + 1) mem[i] <= {WIDTH{1'b0}};
    end else begin
      if (do_push) begin
        mem[wptr] <= din;
        wptr      <= wptr + 1'b1;
      end
      if (do_pop) rptr <= rptr + 1'b1;
      case ({do_push, do_pop})
        2'b10:   count <= count + 1'b1;
        2'b01:   count <= count - 1'b1;
        default: ;
      endcase
    end
  end

`ifdef FORMAL
  // Proved with SymbiYosys (formal/fifo.sby): occupancy bounds and flag consistency.
  always @(*) begin
    if (rst_n) begin
      assert (count <= DEPTH[AW:0]);
      assert (full  == (count == DEPTH[AW:0]));
      assert (empty == (count == {(AW+1){1'b0}}));
      assert (wptr - rptr == count[AW-1:0]);
    end
  end
`endif

endmodule
