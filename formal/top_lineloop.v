`default_nettype none
// Formal harness: the line coder's output wired into the line decoder, for ANY coding table.
//
// The table, chips per bit, mode, idle level, receiver alignment and the message are all free
// constants (anyconst), so one run covers every table at once. Assumed, as docs/line-code-atlas.md
// states them:
//   - the table is decodable: for each previous bit the entries for 0 and 1 differ;
//   - the first edge of the frame is the start of chip `align` of the first symbol.
// Proved (bounded, NB message bits): every bit the decoder delivers equals the bit that was
// sent, in order, with no error flag, and all NB bits arrive -- unless the data has more than
// 16 chips in a row with no edge, which ends the frame early by design.
module top_lineloop (input wire clk);
  parameter NB  = 8;
  parameter DIV = 2;

  (* anyconst *) reg [15:0]   tbl;
  (* anyconst *) reg [1:0]    km;       // chips per bit - 1
  (* anyconst *) reg          toggle;
  (* anyconst *) reg          idle;
  (* anyconst *) reg          align;
  (* anyconst *) reg [NB-1:0] data;     // data[0] is sent first

  wire [31:0] cfg   = {12'd0, idle, toggle, km, tbl};
  wire [15:0] rxcfg = {10'd0, align, 5'd0};

  wire [3:0] kmask = (4'd2 << km) - 4'd1;
  wire [3:0] e00 = tbl[3:0]   & kmask;
  wire [3:0] e01 = tbl[7:4]   & kmask;
  wire [3:0] e10 = tbl[11:8]  & kmask;
  wire [3:0] e11 = tbl[15:12] & kmask;
  always @(*) assume (e00 != e01 && e10 != e11);

  // first symbol: the previous bit is 0
  wire [3:0] ef    = data[0] ? e01 : e00;
  wire       edge0 = toggle ? ef[0] : (ef[0] != idle);
  wire       edge1 = toggle ? ef[1] : (ef[1] != ef[0]);
  wire       use_align = align & (km != 2'd0);
  always @(*) assume (use_align ? (!edge0 && edge1) : edge0);

  reg [7:0] t = 8'd0;
  always @(posedge clk) if (t != 8'hFF) t <= t + 8'd1;

  wire rst_n    = (t != 8'd0);
  wire tx_flush = (t == 8'd1);
  wire rx_clr   = (t == 8'd4);
  wire run      = (t >= 8'd5);
  wire push     = (t == 8'd5);

  wire        can_push, line, tx_idle, active, eof, err, txv, txb, rxv, rxb;
  wire [31:0] rbuf;
  wire [5:0]  rcnt;

  linecoder u_tx (.clk(clk), .rst_n(rst_n), .en(run), .flush(tx_flush), .cfg(cfg),
      .div(16'd0 + DIV), .push(push), .pdata({{(32-NB){1'b0}}, data}), .pn(6'd0 + NB),
      .can_push(can_push), .line(line), .idle(tx_idle), .tap_valid(txv), .tap_bit(txb));

  linedec u_rx (.clk(clk), .rst_n(rst_n), .en(run), .clr(rx_clr), .lccfg(cfg),
      .div(16'd0 + DIV), .rxcfg(rxcfg), .din(line), .take(1'b0), .tn(6'd1), .rbuf(rbuf),
      .rcnt(rcnt), .active(active), .eof(eof), .err(err), .tap_valid(rxv), .tap_bit(rxb));

  // a frame that ended before all NB bits arrived (a run of more than 16 chips)
  reg early = 1'b0;
  always @(posedge clk) if (rst_n && eof && rcnt < NB) early <= 1'b1;
  wire cut = early | (eof && rcnt < NB);

  wire [5:0]  have = (rcnt > NB) ? 6'd0 + NB : rcnt;
  wire [31:0] mask = (32'd1 << have) - 32'd1;

  // latest clock by which all NB bits must have arrived
  localparam [7:0] T_END = 8'd8 + NB * 4 * DIV + 8'd4;

  always @(*) begin
    if (rst_n && !cut) begin
      assert (((rbuf ^ {{(32-NB){1'b0}}, data}) & mask) == 32'd0);   // every delivered bit is right
      if (rcnt <= NB) assert (!err);                                 // no error inside the message
      if (t >= T_END) assert (rcnt >= NB);                           // and all of them arrive
    end
  end

`ifdef REACH
  // Not a property: a check that the harness is not empty. The `reach` task expects this to
  // FAIL, which shows that a 4-chip toggle-mode message does get all the way through.
  always @(*) assert (!(rst_n && !cut && rcnt == NB && km == 2'd3 && toggle));
`endif
endmodule
