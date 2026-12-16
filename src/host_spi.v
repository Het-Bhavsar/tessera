/*
 * Copyright (c) 2026 Tessera authors
 * SPDX-License-Identifier: Apache-2.0
 *
 * Host interface: SPI target, mode 0 (CPOL=0, CPHA=0), MSB first.
 * SCK, CS_N and MOSI are oversampled by the system clock after a 2-flop
 * synchronizer, so SCK must be at most clk/16 (3.75 MHz at 60 MHz).
 *
 * Frame (CS_N low for the whole frame):
 *   byte 0      : {rw, addr[6:0]}   rw = 1 write, 0 read
 *   bytes 1..4  : 32-bit data, MSB first
 *                 write: host sends data on MOSI
 *                 read : chip returns data on MISO
 *
 * MISO changes after SCK falling edges; the host samples on rising edges.
 * The register file itself lives in the parent: this block presents
 * reg_addr / reg_wdata / reg_we for writes and reg_re + reg_rdata for reads.
 */

`default_nettype none

module host_spi (
    input  wire        clk,
    input  wire        rst_n,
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

  reg        sck_d;
  wire       sck_rise = sck & ~sck_d;
  wire       sck_fall = ~sck & sck_d;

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
      reg_we  <= 1'b0;
      reg_re  <= 1'b0;
      load_tx <= reg_re;

      if (load_tx) tx_sr <= reg_rdata;

      if (cs_n) begin
        bit_cnt <= 6'd0;
        tx_sr   <= 32'd0;
      end else begin
        if (sck_rise) begin
          bit_cnt <= bit_cnt + 6'd1;
          if (bit_cnt < 6'd8) begin
            cmd_sr <= {cmd_sr[5:0], mosi};
            if (bit_cnt == 6'd7) begin
              rw       <= cmd_sr[6];
              reg_addr <= {cmd_sr[5:0], mosi};
              if (!cmd_sr[6]) reg_re <= 1'b1;   // read: fetch now, data out from next falling edge
            end
          end else if (bit_cnt < 6'd40) begin
            rx_sr <= {rx_sr[29:0], mosi};
            if (bit_cnt == 6'd39 && rw) begin
              reg_wdata <= {rx_sr[30:0], mosi};
              reg_we    <= 1'b1;
            end
          end
        end
        // Shift out on falling edges after the first data bit has been presented.
        // The first data bit (tx_sr[31]) is valid right after load_tx; the falling
        // edge after bit 8 must not shift, so only shift from bit 9 onwards.
        if (sck_fall && bit_cnt > 6'd8 && bit_cnt <= 6'd40) begin
          tx_sr <= {tx_sr[30:0], 1'b0};
        end
      end
    end
  end

endmodule
