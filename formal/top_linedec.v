`default_nettype none
// Formal harness: any line input, any coding config (held constant), any reads.
module top_linedec (input wire clk, input wire en, input wire clr, input wire din,
                    input wire take, input wire [5:0] tn);
  (* anyconst *) reg [31:0] lccfg;
  (* anyconst *) reg [15:0] div;
  (* anyconst *) reg [15:0] rxcfg;
  reg init = 1'b1;
  always @(posedge clk) init <= 1'b0;
  wire rst_n = ~init;
  always @(*) assume (tn >= 6'd1 && tn <= 6'd32);
  always @(*) assume (div <= 16'd3);
  wire [31:0] rbuf; wire [5:0] rcnt; wire active, eof, err, tap_valid, tap_bit;
  linedec dut (.clk(clk), .rst_n(rst_n), .en(en), .clr(clr), .lccfg(lccfg), .div(div),
      .rxcfg(rxcfg), .din(din), .take(take), .tn(tn), .rbuf(rbuf), .rcnt(rcnt), .active(active),
      .eof(eof), .err(err), .tap_valid(tap_valid), .tap_bit(tap_bit));
endmodule
