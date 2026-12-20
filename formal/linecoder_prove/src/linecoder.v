/*
 * Copyright (c) 2026 Tessera authors
 * SPDX-License-Identifier: Apache-2.0
 *
 * Table-driven line coder with programmable bit stuffing.
 *
 * Every data bit becomes a symbol of K chips (K = 1..4), each chip lasting
 * `div` clocks. The chip pattern comes from a 16-bit table indexed by
 * {previous bit, current bit}; entry e is table[4e+3:4e], chip i is bit i.
 * In absolute mode a chip is the line level; in toggle mode a 1 chip flips
 * the line. This covers NRZ, NRZI, Manchester, differential Manchester,
 * biphase-mark (S/PDIF, AES3) and Miller with no RTL change.
 *
 * Stuffing (stuff_n != 0): mode 0 inserts a 0 after stuff_n ones (USB, HDLC);
 * mode 1 inserts the complement after stuff_n equal bits (CAN).
 * Stuff bits are coded like data bits but are not sent to the CRC tap.
 *
 * cfg: [15:0] table  [17:16] K-1  [18] toggle mode  [19] idle level
 *      [20] differential (pin+1 = ~line)  [25:21] pin  [26] CRC tap
 *      [30:27] stuff_n  [31] stuff mode
 */

`default_nettype none

module linecoder (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        en,
    input  wire        flush,      // drop buffered bits and return to idle
    input  wire [31:0] cfg,
    input  wire [15:0] div,
    input  wire        push,
    input  wire [31:0] pdata,      // pdata[0] goes on the wire first
    input  wire [5:0]  pn,         // 1..32
    output wire        can_push,
    output reg         line,
    output wire        idle,
    output reg         tap_valid,
    output reg         tap_bit
);

  wire [15:0] table_bits = cfg[15:0];
  wire [1:0]  kmax       = cfg[17:16];
  wire        toggle     = cfg[18];
  wire        idle_lvl   = cfg[19];
  wire [3:0]  stuff_n    = cfg[30:27];
  wire        stuff_mode = cfg[31];

  reg [31:0] sbuf;
  reg [5:0]  cnt;
  reg [15:0] divc;
  reg [1:0]  chip;
  reg        in_sym;
  reg [3:0]  entry;
  reg        prev_bit;
  reg [3:0]  run;
  reg        last;
  reg        stuff_pend;
  reg        stuff_bit;

  assign can_push = ({1'b0, cnt} + {1'b0, pn}) <= 7'd32;
  assign idle     = ~in_sym & (cnt == 6'd0) & ~stuff_pend;

  wire boundary  = (divc == 16'd0) | ~in_sym;
  wire sym_start = ~in_sym | (chip == kmax);
  wire have_bit  = stuff_pend | (cnt != 6'd0);
  wire nbit      = stuff_pend ? stuff_bit : sbuf[0];
  wire [3:0] nentry = table_bits[{prev_bit, nbit, 2'b00} +: 4];
  wire [31:0] pmask = 32'hFFFF_FFFF >> (6'd32 - pn);
  wire [15:0] reload = (div == 16'd0) ? 16'd0 : div - 1'b1;

  // stuffing bookkeeping for the bit about to start
  reg [3:0] run_nx;
  reg       stuff_now;
  always @(*) begin
    run_nx    = run;
    stuff_now = 1'b0;
    if (stuff_n != 4'd0) begin
      if (!stuff_mode) begin
        run_nx = nbit ? run + 1'b1 : 4'd0;
      end else begin
        run_nx = (nbit == last) ? run + 1'b1 : 4'd1;
      end
      if (run_nx == stuff_n) stuff_now = 1'b1;
    end
  end

  always @(posedge clk) begin
    tap_valid <= 1'b0;
    if (!rst_n) begin
      sbuf       <= 32'd0;
      cnt        <= 6'd0;
      divc       <= 16'd0;
      chip       <= 2'd0;
      in_sym     <= 1'b0;
      entry      <= 4'd0;
      prev_bit   <= 1'b0;
      run        <= 4'd0;
      last       <= 1'b0;
      stuff_pend <= 1'b0;
      stuff_bit  <= 1'b0;
      line       <= 1'b0;
      tap_valid  <= 1'b0;
      tap_bit    <= 1'b0;
    end else if (flush) begin
      sbuf       <= 32'd0;
      cnt        <= 6'd0;
      divc       <= 16'd0;
      chip       <= 2'd0;
      in_sym     <= 1'b0;
      prev_bit   <= 1'b0;
      run        <= 4'd0;
      last       <= 1'b0;
      stuff_pend <= 1'b0;
      line       <= idle_lvl;
    end else begin
      if (en && boundary) begin
        divc <= reload;
        if (sym_start) begin
          if (have_bit) begin
            in_sym     <= 1'b1;
            chip       <= 2'd0;
            entry      <= nentry;
            prev_bit   <= nbit;
            last       <= nbit;
            run        <= stuff_now ? (stuff_mode ? run_nx : 4'd0) : run_nx;
            line       <= toggle ? (line ^ nentry[0]) : nentry[0];
            if (stuff_pend) begin
              stuff_pend <= stuff_now;
              stuff_bit  <= ~nbit & stuff_mode;
            end else begin
              tap_valid  <= 1'b1;
              tap_bit    <= nbit;
              stuff_pend <= stuff_now;
              stuff_bit  <= stuff_mode ? ~nbit : 1'b0;
            end
          end else begin
            in_sym <= 1'b0;
            divc   <= 16'd0;
            if (!toggle) line <= idle_lvl;
          end
        end else begin
          chip <= chip + 1'b1;
          line <= toggle ? (line ^ entry[chip + 1'b1]) : entry[chip + 1'b1];
        end
      end else if (en) begin
        divc <= divc - 1'b1;
      end else begin
        in_sym <= 1'b0;
        divc   <= 16'd0;
        if (!toggle) line <= idle_lvl;
      end

      // buffer update: consume one data bit at symbol start, append pushes
      begin : bufupd
        reg [31:0] b;
        reg [5:0]  c;
        b = sbuf;
        c = cnt;
        if (en && boundary && sym_start && have_bit && !stuff_pend) begin
          b = b >> 1;
          c = c - 1'b1;
        end
        if (push && can_push) begin
          b = b | ((pdata & pmask) << c);
          c = c + pn;
        end
        sbuf <= b;
        cnt  <= c;
      end
    end
  end

  wire _unused = &{cfg[26:20], 1'b0};  // pin, differential and CRC tap are used by the engine

`ifdef FORMAL
  // Proved with SymbiYosys (formal/linecoder.sby): the bit buffer never overfills, every bit
  // above the fill count is zero (so appends cannot corrupt queued bits), and in USB/HDLC
  // stuffing mode the run counter never reaches stuff_n (a stuff bit is always scheduled).
  always @(*) begin
    if (rst_n) begin
      assert (cnt <= 6'd32);
      assert ((cnt == 6'd32) || ((sbuf >> cnt) == 32'd0));
      if (stuff_n != 4'd0 && !stuff_mode) assert (run < stuff_n);
    end
  end
`endif

endmodule
