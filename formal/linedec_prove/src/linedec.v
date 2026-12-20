/*
 * Copyright (c) 2026 Tessera authors
 * SPDX-License-Identifier: Apache-2.0
 *
 * Table-driven line decoder with clock recovery, destuffing and CRC tap.
 * It uses the SAME table, chip count, mode and stuffing settings as the line
 * coder (LC_CFG), so every coding Tessera can send it can also receive.
 *
 * Clock recovery: a chip-phase counter (period = LC_DIV clocks) is reset on
 * every input edge (edges sit on chip boundaries) and each chip is sampled in
 * its middle. Between edges it free-runs, so it tolerates drift as long as
 * edges come often enough (bit stuffing guarantees this for USB/CAN/HDLC).
 *
 * Symbol alignment: the first edge after arming starts chip `align` (0 or 1)
 * of a symbol. End of frame: `eof_n` chip periods without an edge.
 *
 * rxcfg (LC_DIV[31:16]): [4:0] pin (used by the engine), [5] align, [9:6] eof_n
 * (0 = 16), [10] CRC tap from RX, [11] invert input.
 */

`default_nettype none

module linedec (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        en,
    input  wire        clr,        // clear buffer and flags, back to hunting
    input  wire [31:0] lccfg,
    input  wire [15:0] div,
    input  wire [15:0] rxcfg,
    input  wire        din,
    input  wire        take,       // consume up to tn bits
    input  wire [5:0]  tn,
    output reg  [31:0] rbuf,
    output reg  [5:0]  rcnt,
    output reg         active,
    output reg         eof,
    output reg         err,
    output reg         tap_valid,
    output reg         tap_bit
);

  wire [15:0] table_bits = lccfg[15:0];
  wire [1:0]  kmax       = lccfg[17:16];
  wire        toggle     = lccfg[18];
  wire [3:0]  stuff_n    = lccfg[30:27];
  wire        stuff_mode = lccfg[31];
  wire        align      = rxcfg[5];
  wire [4:0]  eof_n      = (rxcfg[9:6] == 4'd0) ? 5'd16 : {1'b0, rxcfg[9:6]};
  wire        inv        = rxcfg[11];

  wire [15:0] period = (div == 16'd0) ? 16'd1 : div;
  wire [15:0] half   = period >> 1;

  reg        prev_in;
  reg [15:0] ph;
  reg [4:0]  quiet;
  reg [1:0]  ci;
  reg [3:0]  chips;
  reg        lvl;
  reg        prev_bit;
  reg [3:0]  run;
  reg        last;
  reg        skip_next;

  wire        d     = din ^ inv;
  wire        edge_ = d ^ prev_in;
  wire [15:0] ph_inc = (ph + 16'd1 == period) ? 16'd0 : ph + 16'd1;
  wire [15:0] ph_cur = edge_ ? 16'd0 : ph_inc;
  wire        sample = active & (ph_cur == half);
  wire        sym_done = sample & (ci == kmax);

  // chips of the symbol including the one sampled now
  reg  [3:0] chips_now;
  always @(*) begin
    chips_now     = chips;
    chips_now[ci] = d;
  end

  // pattern to look up: absolute levels, or transitions (toggle mode)
  wire [3:0] prev_chip = {chips_now[2:0], lvl};
  wire [3:0] pat_raw   = toggle ? (chips_now ^ prev_chip) : chips_now;
  wire [3:0] kmask     = (4'd2 << kmax) - 4'd1;
  wire [3:0] pat       = pat_raw & kmask;
  wire [3:0] e0        = table_bits[{prev_bit, 1'b0, 2'b00} +: 4] & kmask;
  wire [3:0] e1        = table_bits[{prev_bit, 1'b1, 2'b00} +: 4] & kmask;
  wire       m0        = (pat == e0);
  wire       m1        = (pat == e1);
  wire       dbit      = m1;
  wire       violation = (m0 == m1);

  // destuffing on the decoded bit
  reg [3:0] run_nx;
  reg       is_stuff, stuff_bad, skip_nx, last_nx;
  always @(*) begin
    run_nx    = run;
    is_stuff  = 1'b0;
    stuff_bad = 1'b0;
    skip_nx   = 1'b0;
    last_nx   = last;
    if (stuff_n != 4'd0) begin
      if (skip_next) begin
        is_stuff  = 1'b1;
        stuff_bad = stuff_mode ? (dbit == last) : dbit;
        run_nx    = stuff_mode ? 4'd1 : 4'd0;
        last_nx   = dbit;
      end else if (!stuff_mode) begin
        run_nx = dbit ? run + 1'b1 : 4'd0;
        if (run_nx == stuff_n) begin skip_nx = 1'b1; run_nx = 4'd0; end
      end else begin
        run_nx  = (dbit == last) ? run + 1'b1 : 4'd1;
        last_nx = dbit;
        if (run_nx == stuff_n) skip_nx = 1'b1;
      end
    end
  end

  wire [5:0] tk = (tn > rcnt) ? rcnt : tn;


  always @(posedge clk) begin
    tap_valid <= 1'b0;
    if (!rst_n) begin
      rbuf <= 32'd0; rcnt <= 6'd0; active <= 1'b0; eof <= 1'b0; err <= 1'b0;
      tap_valid <= 1'b0; tap_bit <= 1'b0; prev_in <= 1'b0; ph <= 16'd0; quiet <= 5'd0;
      ci <= 2'd0; chips <= 4'd0; lvl <= 1'b0; prev_bit <= 1'b0; run <= 4'd0; last <= 1'b0;
      skip_next <= 1'b0;
    end else if (clr) begin
      rbuf <= 32'd0; rcnt <= 6'd0; active <= 1'b0; eof <= 1'b0; err <= 1'b0;
      prev_in <= d; ph <= 16'd0; quiet <= 5'd0; ci <= 2'd0; chips <= 4'd0;
    end else begin
      prev_in <= d;
      begin : body
        reg [31:0] b;
        reg [5:0]  c;
        b = rbuf;
        c = rcnt;
        if (take) begin
          b = b >> tk;
          c = c - tk;
        end
        if (!en) begin
          active <= 1'b0;
        end else if (!active) begin
          if (edge_) begin                     // first edge: start of chip `align`
            active    <= 1'b1;
            eof       <= 1'b0;
            ph        <= 16'd0;
            quiet     <= 5'd0;
            ci        <= {1'b0, align & (kmax != 2'd0)};   // align only means something for K >= 2
            chips     <= {3'd0, prev_in};      // chip 0 (if skipped) had the idle level
            lvl       <= prev_in;
            prev_bit  <= 1'b0;
            run       <= 4'd0;
            last      <= 1'b0;
            skip_next <= 1'b0;
          end
        end else begin
          ph <= ph_cur;
          if (edge_)                         quiet <= 5'd0;
          else if (ph_cur == 16'd0)          quiet <= quiet + 1'b1;
          if (!edge_ && ph_cur == 16'd0 && quiet + 1'b1 >= eof_n) begin
            active <= 1'b0;                  // end of frame
            eof    <= 1'b1;
          end
          if (sample) begin
            chips <= chips_now;
            ci    <= sym_done ? 2'd0 : ci + 1'b1;
          end
          if (sym_done) begin
            lvl       <= chips_now[kmax];
            prev_bit  <= dbit;
            run       <= run_nx;
            last      <= last_nx;
            skip_next <= skip_nx;
            if (violation || stuff_bad) err <= 1'b1;
            if (!is_stuff) begin
              tap_valid <= 1'b1;
              tap_bit   <= dbit;
              if (c != 6'd32) begin
                b = b | ({31'd0, dbit} << c);
                c = c + 1'b1;
              end else begin
                err <= 1'b1;                 // overflow: firmware too slow
              end
            end
          end
        end
        rbuf <= b;
        rcnt <= c;
      end
    end
  end

  wire _unused = &{lccfg[26:19], rxcfg[15:12], rxcfg[10], rxcfg[4:0], 1'b0};

`ifdef FORMAL
  // Proved with SymbiYosys (formal/linedec.sby): the decoded-bit buffer never overfills and
  // bits above the fill count are zero, which is what makes partial end-of-frame reads correct.
  always @(*) begin
    if (rst_n) begin
      assert (rcnt <= 6'd32);
      assert ((rcnt == 6'd32) || ((rbuf >> rcnt) == 32'd0));
      assert (ci <= kmax || !active);
    end
  end
`endif

endmodule
