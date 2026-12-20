`default_nettype none
module top_crc_unit (input wire clk, input wire [31:0] poly, input wire [31:0] init_val,
                     input wire [31:0] cfg, input wire [31:0] xorout, input wire init_p,
                     input wire use_tap, input wire tap_valid, input wire tap_bit, input wire load,
                     input wire [31:0] ldata, input wire [5:0] ln);
  reg init = 1'b1;
  always @(posedge clk) init <= 1'b0;
  wire rst_n = ~init;
  always @(*) assume (ln >= 6'd1 && ln <= 6'd32);
  wire busy; wire [31:0] result;
  crc_unit dut (.clk(clk), .rst_n(rst_n), .poly(poly), .init_val(init_val), .cfg(cfg),
      .xorout(xorout), .init_p(init_p), .use_tap(use_tap), .tap_valid(tap_valid),
      .tap_bit(tap_bit), .load(load), .ldata(ldata), .ln(ln), .busy(busy), .result(result));
endmodule
