/*
 * Copyright (c) 2026 Tessera authors
 * SPDX-License-Identifier: Apache-2.0
 *
 * Tessera - programmable protocol emulator (Jane Street x Tiny Tapeout, IHP SG13CMOS5L)
 *
 * Three engines (NENG) share 24 pins, a global timebase and 8 event lines. A host
 * loads programs and configuration over SPI. Register map: docs/isa.md.
 *
 * Pin vector (24 bits): 0-7 ui_in, 8-15 uo_out, 16-23 uio.
 * Reserved for the host: ui[0] SCK, ui[1] CS_N, ui[2] MOSI, uo[0] MISO.
 * Outputs are registered (one clock of latency, the same for every pin).
 * Engine configuration registers are write-only (saves area); the host keeps a copy.
 */

`default_nettype none

module tt_um_tessera_het (
    input  wire [7:0] ui_in,
    output wire [7:0] uo_out,
    input  wire [7:0] uio_in,
    output wire [7:0] uio_out,
    output wire [7:0] uio_oe,
    input  wire       ena,
    input  wire       clk,
    input  wire       rst_n
);

  localparam NENG = 3;   // 4 did not route on CMOS5L's Metal1-4 (Metal3 112%); see docs/plan.md
`ifdef TESSERA_FPGA
  localparam IMEM_AW = 8;   // FPGA: behavioural memory, inferred as block RAM
`elsif TESSERA_FLOP_IMEM
  localparam IMEM_AW = 4;   // ASIC fallback: 16 flip-flop words per engine (see docs/plan.md, area)
`else
  localparam IMEM_AW = 8;   // IHP SRAM: 256 words per engine
`endif

  // RX FIFOs (TX stays 2 words): engine 0 has 16 words, enough for whole USB packets and, on the
  // quad host link, whole Ethernet frames; engines 1 and 2 have 4. Three 16-word FIFOs filled the
  // die to 74 % and placement failed (CI c446d98, 21 Dec 2026, decisions.md).
  localparam RXF_AW0 = 4;
  localparam RXF_AWN = 2;

  localparam [31:0] ID_VALUE      = 32'h5445_5331;  // "TES1"
  localparam [31:0] VERSION_VALUE = 32'h0000_0005;   // 5: quad host link (4: 16-word RX FIFOs, 3: SPI v2)
  // [23:20] RX FIFO address bits of engines 1+, [17] quad host link, [16] host status byte,
  // [15:12] RX FIFO address bits of engine 0, [11:8] program address bits, [3:0] engines
  localparam [31:0] CAPS_VALUE    = (RXF_AWN << 20) | (32'd1 << 17) | (32'd1 << 16) | (RXF_AW0 << 12) |
                                    (IMEM_AW << 8) | NENG;

  // ---------------- reset ----------------
  // rst_n is registered twice before anything uses it (a reset synchronizer, 2 clocks of latency).
  // The 20 Dec 16-word RX FIFOs pushed the reset tree past the slow corner when rst_n went straight
  // from the pad (3.3 ns external input delay) through ~20 buffers to every flop (about 4,000); from a flop the
  // tree has the whole clock period. These two flops are the reset itself, so they have none.
  reg  [1:0] rst_sync;
  always @(posedge clk) rst_sync <= {rst_sync[0], rst_n};
  wire rst_i = rst_sync[1];

  // ---------------- inputs ----------------
  wire [7:0] ui_s, uio_s, ui_s1, uio_s1;
  // ui[1] is the host's CS_N: it reads 1 (not selected) during reset, so no frame starts at reset
  sync2 #(.WIDTH(8), .RST_VAL(8'h02)) u_sync_ui  (.clk(clk), .rst_n(rst_i), .d_async(ui_in),  .q(ui_s),  .q1(ui_s1));
  sync2 #(.WIDTH(8)) u_sync_uio (.clk(clk), .rst_n(rst_i), .d_async(uio_in), .q(uio_s), .q1(uio_s1));

  reg  [7:1] uo_q;
  reg  [7:0] uio_out_q, uio_oe_q;
  wire       host_miso;
  wire [23:0] pins_in = {uio_s, uo_q, 1'b0, ui_s};
  // Engines get the first synchronizer stage and register the second stage locally, so no
  // logic hangs off one flop driving all three engines across the die (60 MHz, 16 Dec 2026).
  // Each local copy holds exactly the same value as pins_in (but for ui[1], which reads 1 here
  // and 0 in the engines during reset and the 2 clocks after it, before any engine can run).
  wire [23:0] pins_s1 = {uio_s1, uo_q, 1'b0, ui_s1};

  // ---------------- timebase ----------------
  wire [31:0] now;
  timebase u_timebase (.clk(clk), .rst_n(rst_i), .now(now));

  // ---------------- host SPI ----------------
  wire [6:0]  reg_addr;
  wire [31:0] reg_wdata;
  wire        reg_we, reg_re;
  reg  [31:0] reg_rdata;

  // Status byte sent on MISO during every frame's command byte: per engine {TX space, RX data},
  // engine 0 in bits 7:6, then a fixed 2'b01 so the host can tell a live link from a stuck MISO.
  // (engines 0-2 only: with a 4th engine its flags stay in its STATUS register)
  wire [2*NENG-1:0] fifo_flags_all;
  /* verilator lint_off UNUSEDSIGNAL */  // low bits: padding so NENG can change without a zero-width replication
  wire [15:0] flags_wide = {fifo_flags_all, {(16-2*NENG){1'b0}}};
  /* verilator lint_on UNUSEDSIGNAL */
  wire [7:0]  host_status = {flags_wide[15:10], 2'b01};
  /* verilator lint_off UNUSEDSIGNAL */  // bits 1:0 are the constant 0b01 marker
  wire [7:0]  host_status_q;                 // as sampled for the current frame
  /* verilator lint_on UNUSEDSIGNAL */

  reg        quad_en;                        // HOSTCFG[0]: quad host link (ui7:5 in, uo7:5 out)
  wire [3:1] host_miso_q;
  host_spi u_host (
      .clk(clk), .rst_n(rst_i), .status(host_status), .status_q(host_status_q),
      .sck(ui_s[0]), .cs_n(ui_s[1]), .mosi(ui_s[2]), .mosi_q(ui_s[7:5]), .miso(host_miso),
      .miso_q(host_miso_q), .quad_en(quad_en),
      .reg_addr(reg_addr), .reg_wdata(reg_wdata), .reg_we(reg_we), .reg_re(reg_re),
      .reg_rdata(reg_rdata));

  wire       is_eng  = reg_addr[6:4] != 3'd0 && reg_addr[6:4] <= NENG;
  wire [1:0] eidx    = reg_addr[5:4] - 2'd1;
  wire [3:0] ereg    = reg_addr[3:0];

  // ---------------- global registers ----------------
  reg [31:0]        scratch;
  reg [23:0]        gpio_out, gpio_oe;
  reg [NENG-1:0]    eng_en;
  reg [7:0]         imem_addr;
  reg [1:0]         imem_sel;
  reg [7:0]         evt;
  wire [NENG*8-1:0] evt_set_all, evt_clr_all;

  // per-engine configuration
  reg [31:0] cfg_pin   [0:NENG-1];
  reg [31:0] cfg_side  [0:NENG-1];
  reg [31:0] cfg_shift [0:NENG-1];   // [15:0] as written; [27:16] the decoded thresholds (below)
  // SHIFTCFG's push/pull thresholds (0 or > 32 means 32) are decoded once, when the host writes
  // the register, into cfg_shift[21:16] (push) and [27:22] (pull), so the engine's IN/OUT/autopull
  // paths start at a 6-bit register instead of a compare and mux (FPGA timing, 20 Dec 2026).
  // Same values in every cycle as decoding in the engine: no change in behaviour.
  function [5:0] thresh6(input [5:0] v);
    begin
      thresh6 = (v == 6'd0 || v > 6'd32) ? 6'd32 : v;
    end
  endfunction
  localparam [31:0] SHIFT_RESET = {4'd0, 6'd32, 6'd32, 16'd0};
  reg [23:0] cfg_mask  [0:NENG-1];
  reg [23:0] cfg_od    [0:NENG-1];
  reg [31:0] cfg_lc    [0:NENG-1];
  reg [31:0] cfg_lcdiv [0:NENG-1];
  reg [31:0] cfg_cpoly [0:NENG-1];
  reg [31:0] cfg_cinit [0:NENG-1];
  reg [31:0] cfg_ccfg  [0:NENG-1];
  reg [31:0] cfg_cxor  [0:NENG-1];

  wire g_we = reg_we & ~is_eng;
  integer e, ev_i;   // one loop variable per always block

  always @(posedge clk) begin
    if (!rst_i) begin
      scratch   <= 32'd0;
      gpio_out  <= 24'd0;
      gpio_oe   <= 24'd0;
      eng_en    <= {NENG{1'b0}};
      quad_en   <= 1'b0;
      imem_addr <= 8'd0;
      imem_sel  <= 2'd0;
      for (e = 0; e < NENG; e = e + 1) begin
        cfg_pin[e]   <= 32'd0;
        cfg_side[e]  <= 32'd0;
        cfg_shift[e] <= SHIFT_RESET;
        cfg_mask[e]  <= 24'd0;
        cfg_od[e]    <= 24'd0;
        cfg_lc[e]    <= 32'd0;
        cfg_lcdiv[e] <= 32'd0;
        cfg_cpoly[e] <= 32'd0;
        cfg_cinit[e] <= 32'd0;
        cfg_ccfg[e]  <= 32'd0;
        cfg_cxor[e]  <= 32'd0;
      end
    end else if (reg_we) begin
      if (!is_eng) begin
        case (reg_addr)
          7'h03: scratch  <= reg_wdata;
          7'h04: gpio_out <= reg_wdata[23:0];
          7'h05: gpio_oe  <= reg_wdata[23:0];
          7'h07: eng_en   <= reg_wdata[NENG-1:0];
          7'h08: begin imem_addr <= reg_wdata[7:0]; imem_sel <= reg_wdata[9:8]; end
          7'h09: imem_addr <= imem_addr + 1'b1;
          7'h0C: quad_en   <= reg_wdata[0];
          default: ;
        endcase
      end else begin
        case (ereg)
          4'h3: cfg_pin[eidx]   <= reg_wdata;
          4'h4: cfg_side[eidx]  <= reg_wdata;
          4'h5: cfg_shift[eidx] <= {4'd0, thresh6(reg_wdata[15:10]), thresh6(reg_wdata[9:4]), reg_wdata[15:0]};
          4'h6: cfg_mask[eidx]  <= reg_wdata[23:0];
          4'h7: cfg_od[eidx]    <= reg_wdata[23:0];
          4'h8: cfg_lc[eidx]    <= reg_wdata;
          4'h9: cfg_lcdiv[eidx] <= reg_wdata;
          4'hA: cfg_cpoly[eidx] <= reg_wdata;
          4'hB: cfg_cinit[eidx] <= reg_wdata;
          4'hC: cfg_ccfg[eidx]  <= reg_wdata;
          4'hD: cfg_cxor[eidx]  <= reg_wdata;
          default: ;
        endcase
      end
    end
  end

  // event fabric: engines set/clear, host can overwrite
  reg [7:0] evs_or, evc_or;
  always @(*) begin
    evs_or = 8'd0;
    evc_or = 8'd0;
    for (ev_i = 0; ev_i < NENG; ev_i = ev_i + 1) begin
      evs_or = evs_or | evt_set_all[ev_i*8 +: 8];
      evc_or = evc_or | evt_clr_all[ev_i*8 +: 8];
    end
  end
  always @(posedge clk) begin
    if (!rst_i)                       evt <= 8'd0;
    else if (g_we && reg_addr == 7'h0A) evt <= reg_wdata[7:0];
    else                              evt <= (evt | evs_or) & ~evc_or;
  end

  // ---------------- engines ----------------
  // Read-back data and pin drives travel as OR-chains from engine NENG-1 (far right) to engine 0
  // (next to the I/O pins at the top-left): one bus width crosses each gap between engines instead
  // of one per engine. Engine Metal3 congestion, 16 Dec 2026.
  wire [(NENG+1)*32-1:0] rd_chain  /* verilator split_var */;
  wire [(NENG+1)*24-1:0] out_chain /* verilator split_var */;
  wire [(NENG+1)*24-1:0] oe_chain  /* verilator split_var */;
  wire [(NENG+1)*24-1:0] own_chain /* verilator split_var */;
  assign rd_chain[NENG*32 +: 32]  = 32'd0;
  assign out_chain[NENG*24 +: 24] = 24'd0;
  assign oe_chain[NENG*24 +: 24]  = 24'd0;
  assign own_chain[NENG*24 +: 24] = 24'd0;

  genvar g;
  generate
    for (g = 0; g < NENG; g = g + 1) begin : eng
      wire [IMEM_AW-1:0] fetch_addr;
      wire [31:0]        instr;
      wire imem_we  = g_we && reg_addr == 7'h09 && imem_sel == g;
      wire restart  = g_we && reg_addr == 7'h07 && reg_wdata[8+g];
      wire flush    = g_we && reg_addr == 7'h07 && reg_wdata[16+g];   // empty this engine's FIFOs
      // A push or pop happens only if this frame's status byte said the FIFO had room / data
      // (engines 0-2; see host_spi.v), so the host's view and the chip's action always agree.
      wire may_push = (g > 2) || host_status_q[7 - 2*(g % 3)];
      wire may_pop  = (g > 2) || host_status_q[6 - 2*(g % 3)];
      wire tx_push  = reg_we && is_eng && eidx == g && ereg == 4'h0 && may_push;
      wire rx_pop   = reg_re && is_eng && eidx == g && ereg == 4'h1 && may_pop;
      wire [31:0] rd_data;
      wire [23:0] pout, poe;
      wire [23:0] mask = cfg_mask[g];
      wire [23:0] od   = cfg_od[g];
      // this engine's contribution, ORed into the chains (masks should not overlap between engines)
      assign rd_chain[g*32 +: 32]  = rd_chain[(g+1)*32 +: 32] | ((is_eng && eidx == g) ? rd_data : 32'd0);
      assign out_chain[g*24 +: 24] = out_chain[(g+1)*24 +: 24] | (mask & ~od & pout);
      // open drain: drive low only; a 1 releases the pin
      assign oe_chain[g*24 +: 24]  = oe_chain[(g+1)*24 +: 24]  | (mask & ((~od & poe) | (od & poe & ~pout)));
      assign own_chain[g*24 +: 24] = own_chain[(g+1)*24 +: 24] | mask;

      imem #(.AW(IMEM_AW)) u_imem (
          .clk(clk), .rst_n(rst_i), .we(imem_we), .waddr(imem_addr[IMEM_AW-1:0]),
          .wdata(reg_wdata), .raddr(fetch_addr), .rdata(instr));

`ifdef TESSERA_FPGA
      // The values PINCFG and CRCCFG take at the next clock edge: the engine keeps decoded copies
      // (pin masks, one-hot shift amounts) in flops written on the same edge (FPGA timing).
      wire        cfg_we    = reg_we && is_eng && eidx == g;
      wire [31:0] cfg_pin_d = (cfg_we && ereg == 4'h3) ? reg_wdata : cfg_pin[g];
      wire [31:0] cfg_crc_d = (cfg_we && ereg == 4'hC) ? reg_wdata : cfg_ccfg[g];
`endif

      engine #(.AW(IMEM_AW), .RXF_AW(g == 0 ? RXF_AW0 : RXF_AWN)) u_engine (
          .clk(clk), .rst_n(rst_i), .enable(eng_en[g]), .restart(restart), .flush(flush), .imem_wr(imem_we),
          .fetch_addr(fetch_addr), .instr(instr), .pins_s1(pins_s1), .evt_in(evt),
          .evt_set(evt_set_all[g*8 +: 8]), .evt_clr(evt_clr_all[g*8 +: 8]),
          .cfg_pin(cfg_pin[g]), .cfg_side(cfg_side[g]), .cfg_shift(cfg_shift[g]),
          .cfg_lc(cfg_lc[g]), .cfg_lcdiv(cfg_lcdiv[g]), .cfg_crc_poly(cfg_cpoly[g]),
          .cfg_crc_init(cfg_cinit[g]), .cfg_crc_cfg(cfg_ccfg[g]), .cfg_crc_xor(cfg_cxor[g]),
`ifdef TESSERA_FPGA
          .cfg_pin_d(cfg_pin_d), .cfg_crc_d(cfg_crc_d),
`endif
          .tx_push(tx_push), .tx_wdata(reg_wdata), .rx_pop(rx_pop),
          .rd_reg(ereg), .rd_data(rd_data),
          .pins_out(pout), .pins_oe(poe),
          .fifo_flags(fifo_flags_all[2*(NENG-1-g) +: 2]));
    end
  endgenerate

  // ---------------- register reads ----------------
  always @(posedge clk) begin
    if (!rst_i) begin
      reg_rdata <= 32'd0;
    end else if (reg_re) begin
      if (!is_eng) begin
        case (reg_addr)
          7'h00:   reg_rdata <= ID_VALUE;
          7'h01:   reg_rdata <= VERSION_VALUE;
          7'h02:   reg_rdata <= now;
          7'h03:   reg_rdata <= scratch;
          7'h04:   reg_rdata <= {8'd0, gpio_out};
          7'h05:   reg_rdata <= {8'd0, gpio_oe};
          7'h06:   reg_rdata <= {8'd0, pins_in};
          7'h07:   reg_rdata <= {{(32-NENG){1'b0}}, eng_en};
          7'h08:   reg_rdata <= {22'd0, imem_sel, imem_addr};
          7'h0A:   reg_rdata <= {24'd0, evt};
          7'h0B:   reg_rdata <= CAPS_VALUE;
          7'h0C:   reg_rdata <= {31'd0, quad_en};
          default: reg_rdata <= 32'd0;
        endcase
      end else begin
        case (ereg)
          4'h1, 4'h2, 4'hE, 4'hF: reg_rdata <= rd_chain[31:0];
          default: reg_rdata <= 32'd0;
        endcase
      end
    end
  end

  // ---------------- pin ownership and output registers ----------------
  wire [23:0] own     = own_chain[23:0];
  wire [23:0] fin_out = out_chain[23:0] | (~own & gpio_out);
  wire [23:0] fin_oe  = oe_chain[23:0]  | (~own & gpio_oe);

  always @(posedge clk) begin
    if (!rst_i) begin
      uo_q      <= 7'd0;
      uio_out_q <= 8'd0;
      uio_oe_q  <= 8'd0;
    end else begin
      uo_q      <= fin_out[15:9];
      uio_out_q <= fin_out[23:16];
      uio_oe_q  <= fin_oe[23:16];
    end
  end

  // Quad host link: uo7:5 carry MISO lanes 3:1 while HOSTCFG[0] is set (engines lose them)
  assign uo_out  = {quad_en ? host_miso_q : uo_q[7:5], uo_q[4:1], host_miso};
  assign uio_out = uio_out_q;
  assign uio_oe  = uio_oe_q;

  wire _unused = &{ena, fin_out[8:0], fin_oe[15:0], 1'b0};

endmodule
