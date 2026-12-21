`default_nettype none
// Formal harness: the landing-register FIFO (LAND = 1, the RX FIFOs) against the plain FIFO
// (LAND = 0) on the same unconstrained push/pop/flush/data: every output equal in every cycle.
// Data width W = 2: every data bit travels the same way, so 2 bits show the data path as well
// as 32 and keep the solver small. AW is set per task in fifo_eq.sby.
module top_fifo_eq #(parameter AW = 4, parameter W = 2) (input wire clk, input wire push, input wire pop, input wire clr, input wire [W-1:0] din);
  reg init = 1'b1;
  always @(posedge clk) init <= 1'b0;
  wire rst_n = ~init;
  wire [W-1:0] d0, d1; wire f0, f1, e0, e1; wire [AW:0] c0, c1;
  fifo #(.WIDTH(W), .AW(AW), .LAND(0)) u0 (.clk(clk), .rst_n(rst_n), .push(push), .din(din), .pop(pop), .clr(clr),
      .dout(d0), .full(f0), .empty(e0), .count(c0));
  fifo #(.WIDTH(W), .AW(AW), .LAND(1)) u1 (.clk(clk), .rst_n(rst_n), .push(push), .din(din), .pop(pop), .clr(clr),
      .dout(d1), .full(f1), .empty(e1), .count(c1));
  always @(*) if (rst_n) assert (d0 == d1 && f0 == f1 && e0 == e1 && c0 == c1);
endmodule
