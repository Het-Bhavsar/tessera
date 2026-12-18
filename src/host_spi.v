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
    output wire        miso,
    // register bus
    output reg  [6:0]  reg_addr,
    output reg  [31:0] reg_wdata,
    output reg         reg_we,
    output reg         reg_re,      // one-cycle pulse: parent must present reg_rdata next cycle
    input  wire [31:0] reg_rdata
);

  reg        sck_d, cs_d;
  wire       sck_rise = sck & ~sck_d;
  wire       cs_fall  = ~cs_n & cs_d;

  reg  [5:0] bit_cnt;     // counts received bits in the frame (0..40)
  reg  [6:0] cmd_sr;      // rw + addr[6:1] while the command byte arrives
  reg [30:0] rx_sr;
  reg [31:0] tx_sr;
  reg        rw;
  reg        load_tx;     // load tx_sr from reg_rdata (one cycle after reg_re)

  assign miso = ~cs_n & tx_sr[31];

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
        tx_sr    <= {status, 24'd0};         // status bit 7 on MISO before the first edge
        status_q <= status;
      end else if (load_tx) begin
        tx_sr   <= reg_rdata;                // read data, bit 31 first
      end else if (sck_rise && bit_cnt < 6'd40) begin
        // launch the next bit; after the 8th edge MISO idles at 0 until load_tx (reads)
        tx_sr   <= {tx_sr[30:0], 1'b0};
      end

      if (!cs_n && sck_rise) begin
        bit_cnt <= bit_cnt + 6'd1;
        if (bit_cnt < 6'd8) begin
          cmd_sr <= {cmd_sr[5:0], mosi};
          if (bit_cnt == 6'd7) begin
            rw       <= cmd_sr[6];
            reg_addr <= {cmd_sr[5:0], mosi};
            if (!cmd_sr[6]) reg_re <= 1'b1;   // read: fetch now, bit 31 on MISO ~3 clocks later
          end
        end else if (bit_cnt < 6'd40) begin
          rx_sr <= {rx_sr[29:0], mosi};
          if (bit_cnt == 6'd39 && rw) begin
            reg_wdata <= {rx_sr[30:0], mosi};
            reg_we    <= 1'b1;
          end
        end
      end
    end
  end

endmodule
