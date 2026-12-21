/*
 * Copyright (c) 2026 Tessera authors
 * SPDX-License-Identifier: Apache-2.0
 *
 * Programmable bit-serial CRC: width 1..32, any polynomial, any init,
 * optional reflected output, any xor-out. Input reflection is the bit order
 * the engine feeds (OUT shift direction), so all standard CRCs are covered.
 *
 * One bit per clock from either the engine (load up to 32 bits, processed
 * oldest first) or the line coder tap (data bits only, stuff bits excluded).
 *
 * cfg[4:0] width-1, cfg[5] reflect output.
 */

`default_nettype none

module crc_unit (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [31:0] poly,
    input  wire [31:0] init_val,
    input  wire [31:0] cfg,
`ifdef TESSERA_FPGA
    input  wire [31:0] cfg_d,      // the value cfg takes at the next clock edge
`endif
    input  wire [31:0] xorout,
    input  wire        init_p,     // load init value, drop pending bits
    input  wire        use_tap,
    input  wire        tap_valid,
    input  wire        tap_bit,
    input  wire        load,       // only accepted when !busy
    input  wire [31:0] ldata,      // ldata[0] is processed first
    input  wire [5:0]  ln,         // 1..32
    output wire        busy,
    output wire [31:0] result
);

  wire [4:0]  wm1  = cfg[4:0];
`ifdef TESSERA_FPGA
  // FPGA build: the width mask and the reflect shift amount (one-hot) are flops written on the
  // same edge as cfg, so they are right in every cycle that cfg is. `result` feeds MOV, which was
  // one of the longest 60 MHz paths on the Trion (fpga/vaaman/efinity/timing-closure-60mhz.md).
  reg  [31:0] mask, refl_oh;
  always @(posedge clk) begin
    if (!rst_n) begin
      mask    <= 32'd1;                                  // cfg = 0: width 1
      refl_oh <= 32'h8000_0000;
    end else begin
      mask    <= {32{1'b1}} >> (5'd31 - cfg_d[4:0]);
      refl_oh <= 32'd1 << (5'd31 - cfg_d[4:0]);
    end
  end
`else
  wire [31:0] mask = {32{1'b1}} >> (5'd31 - wm1);
`endif

  reg [31:0] crc;
  reg [31:0] sbuf;
  reg [5:0]  cnt;

  assign busy = (cnt != 6'd0);

  wire feed = use_tap ? tap_valid : (cnt != 6'd0);
  wire bitv = use_tap ? tap_bit : sbuf[0];

  wire        fb     = crc[wm1] ^ bitv;
  wire [31:0] shl    = (crc << 1) & mask;
  wire [31:0] crc_nx = fb ? (shl ^ (poly & mask)) : shl;

  // reflect within width: reverse all 32 bits, then shift down
  reg [31:0] rev;
  integer i;
  always @(*) begin
    for (i = 0; i < 32; i = i + 1) rev[i] = crc[31-i];
  end
`ifdef TESSERA_FPGA
  reg [31:0] refl;                                       // rev >> (31 - wm1), as an AND-OR
  integer j;
  always @(*) begin
    refl = 32'd0;
    for (j = 0; j < 32; j = j + 1) refl = refl | ((rev >> j) & {32{refl_oh[j]}});
  end
  wire _unused_fpga = &{cfg_d[31:5], 1'b0};
`else
  wire [31:0] refl = rev >> (5'd31 - wm1);
`endif

  assign result = ((cfg[5] ? refl : crc) ^ xorout) & mask;

  always @(posedge clk) begin
    if (!rst_n) begin
      crc  <= 32'd0;
      sbuf <= 32'd0;
      cnt  <= 6'd0;
    end else if (init_p) begin
      crc  <= init_val & mask;
      cnt  <= 6'd0;
    end else begin
      if (feed) crc <= crc_nx;
      if (!use_tap && cnt != 6'd0) begin
        sbuf <= sbuf >> 1;
        cnt  <= cnt - 1'b1;
      end else if (load && cnt == 6'd0) begin
        sbuf <= ldata;
        cnt  <= ln;
      end
    end
  end

  wire _unused = &{cfg[31:6], 1'b0};

`ifdef FORMAL
  // Proved with SymbiYosys (formal/crc_unit.sby): pending bits never exceed 32.
  always @(*) begin
    if (rst_n) assert (cnt <= 6'd32);
  end
`endif

endmodule
