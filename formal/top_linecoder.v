`default_nettype none
// Formal harness: any table/K/mode/stuffing (held constant), any push pattern, any bit count.
module top_linecoder (input wire clk, input wire en, input wire flush, input wire push,
                      input wire [31:0] pdata, input wire [5:0] pn);
  (* anyconst *) reg [31:0] cfg;
  (* anyconst *) reg [15:0] div;
  reg init = 1'b1;
  always @(posedge clk) init <= 1'b0;
  wire rst_n = ~init;
  always @(*) assume (pn >= 6'd1 && pn <= 6'd32);
  always @(*) assume (div <= 16'd3);
  wire can_push, line, idle, tap_valid, tap_bit;
  linecoder dut (.clk(clk), .rst_n(rst_n), .en(en), .flush(flush), .cfg(cfg), .div(div),
      .push(push), .pdata(pdata), .pn(pn), .can_push(can_push), .line(line), .idle(idle),
      .tap_valid(tap_valid), .tap_bit(tap_bit));
endmodule
