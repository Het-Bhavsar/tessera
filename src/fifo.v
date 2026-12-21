/*
 * Copyright (c) 2026 Tessera authors
 * SPDX-License-Identifier: Apache-2.0
 *
 * Synchronous FIFO, 2**AW entries. Push when full and pop when empty are ignored.
 * dout shows the head entry (first-word fall-through).
 * clr empties the FIFO (pointers and count to 0; a push or pop in the same clock is ignored).
 *
 * LAND = 1 (the 16-word RX FIFOs, 21 Dec 2026): a pushed word first lands in one register L and
 * is copied into mem the next clock, so din (the end of the engine's IN/shift path) drives 32
 * flops instead of 2**AW x 32. Every output (dout, full, empty, count) is the same in every cycle
 * as LAND = 0, including dout while empty; formal/fifo.sby proves the two equal (task eq16).
 * Why: CI 59bfbe0 missed the slow corner by 1.05 ns on IR -> IN shifter -> din -> mem[10][4],
 * the last net a long wire to a far-placed mem flop (74 % utilization).
 */

`default_nettype none

module fifo #(
    parameter WIDTH = 32,
    parameter AW    = 2,
    parameter LAND  = 0
) (
    input  wire             clk,
    input  wire             rst_n,
    input  wire             push,
    input  wire [WIDTH-1:0] din,
    input  wire             pop,
    input  wire             clr,     // synchronous flush (CTRL flush bits, 21 Dec 2026)
    output wire [WIDTH-1:0] dout,
    output wire             full,
    output wire             empty,
    output reg  [AW:0]      count
);

  localparam DEPTH = 1 << AW;

  reg [WIDTH-1:0] mem [0:DEPTH-1];
  reg [AW-1:0]    rptr;
  reg [AW-1:0]    wptr;

  // Landing register (LAND = 1): word L belongs at mem[lidx] while lpend is set.
  reg [WIDTH-1:0] land;
  reg [AW-1:0]    lidx;
  reg             lpend;

  assign full  = (count == DEPTH[AW:0]);
  assign empty = (count == {(AW+1){1'b0}});
  assign dout  = (LAND != 0 && lpend && lidx == rptr) ? land : mem[rptr];

  wire do_push = push & ~full & ~clr;
  wire do_pop  = pop & ~empty & ~clr;

  integer i;
  always @(posedge clk) begin
    if (!rst_n) begin
      rptr  <= {AW{1'b0}};
      wptr  <= {AW{1'b0}};
      count <= {(AW+1){1'b0}};
      land  <= {WIDTH{1'b0}};
      lidx  <= {AW{1'b0}};
      lpend <= 1'b0;
      for (i = 0; i < DEPTH; i = i + 1) mem[i] <= {WIDTH{1'b0}};
    end else begin
      if (LAND != 0) begin
        if (lpend) mem[lidx] <= land;          // last clock's word into its slot
        lpend <= do_push;
        if (do_push) begin
          land <= din;
          lidx <= wptr;
        end
      end else if (do_push) begin
        mem[wptr] <= din;
      end
      if (do_push) wptr <= wptr + 1'b1;
      if (do_pop) rptr <= rptr + 1'b1;
      case ({do_push, do_pop})
        2'b10:   count <= count + 1'b1;
        2'b01:   count <= count - 1'b1;
        default: ;
      endcase
      if (clr) begin
        rptr  <= {AW{1'b0}};
        wptr  <= {AW{1'b0}};
        count <= {(AW+1){1'b0}};
      end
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
