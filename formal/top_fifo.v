`default_nettype none
// Formal harness: unconstrained push/pop/data; reset in the first cycle.
// AW is set per task in fifo.sby (1 = the 2-word TX FIFO, 4 = the 16-word RX FIFO).
module top_fifo #(parameter AW = 1) (input wire clk, input wire push, input wire pop, input wire clr, input wire [31:0] din);
  reg init = 1'b1;
  always @(posedge clk) init <= 1'b0;
  wire rst_n = ~init;
  wire [31:0] dout; wire full, empty; wire [AW:0] count;
  fifo #(.WIDTH(32), .AW(AW)) dut (.clk(clk), .rst_n(rst_n), .push(push), .din(din), .pop(pop), .clr(clr),
      .dout(dout), .full(full), .empty(empty), .count(count));
endmodule
