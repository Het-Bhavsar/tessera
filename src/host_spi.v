/*
 * Copyright (c) 2026 Tessera authors
 * SPDX-License-Identifier: Apache-2.0
 *
 * Host interface (v2, 18 Dec 2026): SPI target, mode 0 (CPOL=0, CPHA=0), MSB first.
 * SCK, CS_N and MOSI come through a 2-flop synchronizer and are sampled by the
 * system clock.
 *
 * Frame (CS_N low for the whole frame):
 *   byte 0      : {rw, addr[6:0]}   rw = 1 write, 0 read
 *   bytes 1..4  : 32-bit data, MSB first
 *                 write: host sends data on MOSI
 *                 read : chip returns data on MISO
 *
 * MISO, also MSB first, always carries 40 bits:
 *   bits 39..32 : status byte, captured when CS_N falls (engine FIFO flags, see the
 *                 parent); this lets the host push or pop in one frame and learn from
 *                 the same frame whether the FIFO had room / data. The captured byte is
 *                 also the decision: the parent only pushes / pops when it said so, so
 *                 a FIFO that changes during the frame can never make the host's view
 *                 and the chip's action disagree (no lost or duplicated words).
 *   bits 31..0  : read data (reads) or zeros (writes)
 *
 * Timing: the chip launches each MISO bit right after it sees the SCK rising edge that
 * samples the previous one (2-flop sync + edge detect: 3-4 clocks), so the host's next
 * rising edge finds it settled a whole SCK period later. Reads need the register value
 * ~6 clocks after the 8th rising edge. Hence SCK <= clk/8 (7.5 MHz at 60 MHz), CS_N low
 * at least 8 clocks before the first rising edge, and SCK high and low for at least 4
 * clocks each. (v1 changed MISO after falling edges and needed SCK <= clk/16.)
 *
 * Quad mode (VERSION 5, 20 Dec 2026), switched on by the parent's HOSTCFG register and latched
 * when CS_N falls, so a frame is all one mode: the same 40 bits move 4 per SCK edge on 4 lanes,
 * 10 edges per frame instead of 40. MOSI lanes {3,2,1,0} = {ui7, ui6, ui5, ui2}, MISO lanes
 * {3,2,1,0} = {uo7, uo6, uo5, uo0}; lane 3 carries the most significant bit of each nibble.
 * Command 2 edges, data 8 edges; the status byte goes out as 2 nibbles during the command and
 * read data starts on the 3rd edge, with the same 8-clock slot for the register read as before.
 * The SCK rule is unchanged (<= clk/8), so a frame takes ~104 clocks instead of ~344.
 * The register file itself lives in the parent: this block presents
 * reg_addr / reg_wdata / reg_we for writes and reg_re + reg_rdata for reads.
 */

`default_nettype none

module host_spi (
    input  wire        clk,
    input  wire        rst_n,
    input  wire [7:0]  status,      // sampled when CS_N falls
    output reg  [7:0]  status_q,    // the byte sampled for this frame
    // synchronized pins
    input  wire        sck,
    input  wire        cs_n,
    input  wire        mosi,
    input  wire [3:1]  mosi_q,      // quad lanes 1-3
    output wire        miso,
    output wire [3:1]  miso_q,      // quad lanes 1-3 (the parent drives them only in quad mode)
    input  wire        quad_en,     // HOSTCFG[0]: the next frame is quad
    // register bus
    output reg  [6:0]  reg_addr,
    output reg  [31:0] reg_wdata,
    output reg         reg_we,
    output reg         reg_re,      // one-cycle pulse: parent must present reg_rdata next cycle
    input  wire [31:0] reg_rdata,
    // Engine links borrow reg_wdata as their holding register (saves 32 flops and the FIFO input
    // muxes). A host word arriving in the same clock wins: the parent must check wdata_load.
    output wire        wdata_load,
    input  wire        lk_we,
    input  wire [31:0] lk_wdata
);

  reg        sck_d, cs_d;
  wire       sck_rise = sck & ~sck_d;
  wire       cs_fall  = ~cs_n & cs_d;

  reg  [5:0] bit_cnt;     // counts received bits in the frame (0..40)
  reg  [6:0] cmd_sr;      // the command bits received so far
  reg [30:0] rx_sr;
  reg [31:0] tx_sr;
  reg        rw;
  reg        load_tx;     // load tx_sr from reg_rdata (one cycle after reg_re)
  reg        q;           // this frame is quad (quad_en when CS_N fell)

  wire [5:0] step     = q ? 6'd4 : 6'd1;                   // bits per SCK edge
  wire [3:0] lanes_in = {mosi_q, mosi};
  wire [7:0] cmd_full = q ? {cmd_sr[3:0], lanes_in} : {cmd_sr[6:0], mosi};

  assign wdata_load = ~cs_n & sck_rise & rw & (bit_cnt == 6'd40 - step);

  assign miso   = ~cs_n & (q ? tx_sr[28] : tx_sr[31]);
  assign miso_q = (~cs_n & q) ? tx_sr[31:29] : 3'd0;

  always @(posedge clk) begin
    if (!rst_n) begin
      sck_d     <= 1'b0;
      cs_d      <= 1'b1;
      status_q  <= 8'd0;
      bit_cnt   <= 6'd0;
      cmd_sr    <= 7'd0;
      rx_sr     <= 31'd0;
      tx_sr     <= 32'd0;
      rw        <= 1'b0;
      load_tx   <= 1'b0;
      q         <= 1'b0;
      reg_addr  <= 7'd0;
      reg_wdata <= 32'd0;
      reg_we    <= 1'b0;
      reg_re    <= 1'b0;
    end else begin
      sck_d   <= sck;
      cs_d    <= cs_n;
      reg_we  <= 1'b0;
      reg_re  <= 1'b0;
      load_tx <= reg_re;

      if (cs_n) begin
        bit_cnt <= 6'd0;
        tx_sr   <= 32'd0;
      end else if (cs_fall) begin
        tx_sr    <= {status, 24'd0};         // status bit 7 (quad: bits 7-4) out before the first edge
        status_q <= status;
        q        <= quad_en;
      end else if (load_tx) begin
        tx_sr   <= reg_rdata;                // read data, bit 31 first
      end else if (sck_rise && bit_cnt < 6'd40) begin
        // launch the next bit; after the 8th edge MISO idles at 0 until load_tx (reads)
        tx_sr   <= q ? {tx_sr[27:0], 4'd0} : {tx_sr[30:0], 1'b0};
      end

      if (!cs_n && sck_rise) begin
        bit_cnt <= bit_cnt + step;
        if (bit_cnt < 6'd8) begin
          cmd_sr <= cmd_full[6:0];
          if (bit_cnt == 6'd8 - step) begin
            rw       <= cmd_full[7];
            reg_addr <= cmd_full[6:0];
            if (!cmd_full[7]) reg_re <= 1'b1;  // read: fetch now, bit 31 on MISO ~3 clocks later
          end
        end else if (bit_cnt < 6'd40) begin
          rx_sr <= q ? {rx_sr[26:0], lanes_in} : {rx_sr[29:0], mosi};
        end
      end
      if (wdata_load) begin
        reg_wdata <= q ? {rx_sr[27:0], lanes_in} : {rx_sr[30:0], mosi};
        reg_we    <= 1'b1;
      end else if (lk_we) begin
        reg_wdata <= lk_wdata;
      end
    end
  end

endmodule
