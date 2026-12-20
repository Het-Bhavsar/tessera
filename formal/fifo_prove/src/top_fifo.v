`default_nettype none
// Formal harness: unconstrained push/pop/data; reset in the first cycle.
module top_fifo (input wire clk, input wire push, input wire pop, input wire [31:0] din);
  reg init = 1'b1;
  always @(posedge clk) init <= 1'b0;
  wire rst_n = ~init;
  wire [31:0] dout; wire full, empty; wire [1:0] count;
  fifo #(.WIDTH(32), .AW(1)) dut (.clk(clk), .rst_n(rst_n), .push(push), .din(din), .pop(pop),
      .dout(dout), .full(full), .empty(empty), .count(count));
endmodule
