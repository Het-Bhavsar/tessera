/*
 * Copyright (c) 2026 Tessera authors
 * SPDX-License-Identifier: Apache-2.0
 *
 * One Tessera engine: a small state machine processor that runs one 32-bit
 * instruction per clock (plus delay cycles). ISA: docs/isa.md (v0).
 *
 * Pins are a 24-bit vector: 0-7 ui_in, 8-15 uo_out, 16-23 uio.
 * Pin groups (out, in, set, side-set) are a base pin plus a count; they do not wrap past pin 23.
 *
 * Pipeline (16 Dec 2026, for 60 MHz at the slow corner): program memory has a
 * synchronous read whose clock-to-output is a third of the cycle, so its output
 * goes into an instruction register (IR) and the engine executes from IR.
 *   fetch: fetch_addr -> memory; `fpc` is the address now on `instr` (`fv` = valid)
 *   IR:    instr -> ir (+ pre-decoded n, 32-n, bit mask); `ir_pc`, `ir_v`
 * Cycle rules (deterministic, independent of data):
 *   - every instruction takes 1 cycle + its delay, plus any stall cycles;
 *   - every jmp (taken or not), `out pc` and `mov pc` takes 2 cycles + its delay;
 *   - every ld / st takes 3 cycles + its delay (22 Dec 2026, ISA v1);
 *   - after reset/restart the first instruction executes on the 3rd clock.
 *
 * Data memory (ISA v1): `ld` and `st` use the engine's own 1 KB memory, the one its program is
 * in, through the same single port:
 *   clock 1  the instruction commits; the memory gets the data address instead of the next PC
 *   clock 2  ld: the word is on `instr` and goes into IR (used as a holding register here), so
 *            memory output still ends at IR only; the next instruction is fetched
 *   clock 3  ld: IR -> byte select -> register; the next instruction loads into IR
 * `st cfg.NAME` writes this engine's own configuration registers instead of memory.
 */

`default_nettype none

module engine #(
    parameter AW     = 5,
    parameter RXF_AW = 4    // RX FIFO: 2**RXF_AW words (16), so a whole USB packet fits while the host drains it
) (
    input  wire          clk,
    input  wire          rst_n,
    input  wire          enable,
    input  wire          restart,     // pulse: PC = 0, clear registers, refetch
    input  wire          flush,       // pulse: empty both FIFOs and the line coder's and decoder's bit
                                      // buffers (a clean start for a new program)
    input  wire          imem_wr,     // host wrote this engine's memory this cycle
    input  wire          host_wr,     // host wrote this engine's memory or configuration this cycle
    output reg  [AW-1:0] fetch_addr,
    input  wire [31:0]   instr,
    output wire          st_mem,      // `st` to memory this cycle (address on fetch_addr)
    output wire          st_cfg,      // `st` to configuration register st_off this cycle
    output wire [3:0]    st_off,
    output wire [3:0]    st_ben,      // byte enables
    output wire [31:0]   st_data,
    input  wire [23:0]   pins_s1,     // ui/uio: first sync stage; uo (15:8): output register
    input  wire [7:0]    evt_in,
    output reg  [7:0]    evt_set,
    output reg  [7:0]    evt_clr,
    // configuration registers (see docs/isa.md, "Engine registers")
    input  wire [31:0]   cfg_pin,
    input  wire [31:0]   cfg_side,
    input  wire [31:0]   cfg_shift,
    input  wire [31:0]   cfg_lc,
    input  wire [31:0]   cfg_lcdiv,
    input  wire [31:0]   cfg_crc_poly,
    input  wire [31:0]   cfg_crc_init,
    input  wire [31:0]   cfg_crc_cfg,
    input  wire [31:0]   cfg_crc_xor,
`ifdef TESSERA_FPGA
    input  wire [31:0]   cfg_pin_d,   // the values cfg_pin and cfg_crc_cfg take at the next
    input  wire [31:0]   cfg_crc_d,   // clock edge (for the decoded copies below)
`endif
    // host FIFOs
    input  wire          tx_push,
    input  wire [31:0]   tx_wdata,
    input  wire          rx_pop,
    input  wire [3:0]    rd_reg,      // host read: register offset within this engine
    output reg  [31:0]   rd_data,     // read-back mux is local: 32 wires leave the engine, not 128
    // pins
    output reg  [23:0]   pins_out,
    output reg  [23:0]   pins_oe,
    output wire [1:0]    fifo_flags   // {TX FIFO has space, RX FIFO has data}: host status byte
);

  // ---------------- opcodes ----------------
  // Opcode k (docs/isa.md) is bit k of the one-hot register ir_oh; 16-31 are reserved (no-op).
  localparam integer OH_JMP   = 0;
  localparam integer OH_WAIT  = 1;
  localparam integer OH_WAITT = 2;
  localparam integer OH_IN    = 3;
  localparam integer OH_OUT   = 4;
  localparam integer OH_PUSH  = 5;
  localparam integer OH_PULL  = 6;
  localparam integer OH_MOV   = 7;
  localparam integer OH_SET   = 8;
  localparam integer OH_ALU   = 9;
  localparam integer OH_STAMP = 10;
  localparam integer OH_CRC   = 11;
  localparam integer OH_LC    = 12;
  localparam integer OH_EVT   = 13;
  localparam integer OH_LD    = 14;
  localparam integer OH_ST    = 15;

  // ---------------- helpers ----------------
  // Pin groups do not wrap: base + count must stay within pins 0-23 (bits past 23 are dropped).
  // Plain shifts instead of 24-bit rotators: much less wiring (routing congestion, 15 Dec 2026).
  function [23:0] shl24(input [23:0] v, input [4:0] s);
    begin
      shl24 = v << s;
    end
  endfunction

  function [23:0] shr24(input [23:0] v, input [4:0] s);
    begin
      shr24 = v >> s;
    end
  endfunction

  function [23:0] mask24(input [5:0] c);
    begin
      mask24 = (c >= 6'd24) ? 24'hFF_FFFF : ((24'd1 << c) - 24'd1);
    end
  endfunction

  function [31:0] rev32(input [31:0] v);
    integer k;
    begin
      for (k = 0; k < 32; k = k + 1) rev32[k] = v[31-k];
    end
  endfunction


  function [5:0] sat32(input [6:0] v);
    begin
      sat32 = (v > 7'd32) ? 6'd32 : v[5:0];
    end
  endfunction

`ifdef TESSERA_FPGA
  // Shifts by a one-hot amount (AND-OR instead of five 2:1 stages).
  function [23:0] shl24_oh(input [23:0] v, input [23:0] oh);
    integer k;
    begin
      shl24_oh = 24'd0;
      for (k = 0; k < 24; k = k + 1) shl24_oh = shl24_oh | ((v << k) & {24{oh[k]}});
    end
  endfunction

  function [23:0] shr24_oh(input [23:0] v, input [23:0] oh);
    integer k;
    begin
      shr24_oh = 24'd0;
      for (k = 0; k < 24; k = k + 1) shr24_oh = shr24_oh | ((v >> k) & {24{oh[k]}});
    end
  endfunction

  // OUT data before the pin shift: the low n bits (shift right) or the top n bits (shift left).
  function [23:0] out24(input [31:0] v, input right, input [23:0] nm, input [31:0] nc_oh);
    integer k;
    reg [31:0] top;
    begin
      top = 32'd0;
      for (k = 0; k < 32; k = k + 1) top = top | ((v >> k) & {32{nc_oh[k]}});
      out24 = right ? (v[23:0] & nm) : top[23:0];
    end
  endfunction

  // MOV operation (0 none, 1 invert, 2 reverse, 3 none), low 24 bits.
  function [23:0] mov24(input [31:0] v, input [1:0] op);
    integer k;
    begin
      for (k = 0; k < 24; k = k + 1) mov24[k] = (op == 2'd2) ? v[31-k] : (v[k] ^ (op == 2'd1));
    end
  endfunction
`endif

  // ---------------- configuration fields ----------------
  wire [4:0] out_base  = cfg_pin[4:0];
  wire [4:0] out_count = cfg_pin[9:5];
  wire [4:0] in_base   = cfg_pin[14:10];
  wire [4:0] set_base  = cfg_pin[19:15];
  wire [2:0] set_count = cfg_pin[22:20];
  wire [4:0] jmp_pin   = cfg_pin[27:23];   // 0-23 pins, 24-31 internal status (vpins)
  wire [4:0] side_base = cfg_side[4:0];
  wire [2:0] sbits     = (cfg_side[7:5] > 3'd4) ? 3'd4 : cfg_side[7:5];
  wire [4:0] edge_pin  = cfg_side[12:8];
  wire       in_right  = cfg_shift[0];
  wire       out_right = cfg_shift[1];
  wire       autopush  = cfg_shift[2];
  wire       autopull  = cfg_shift[3];
  wire [5:0] push_th   = cfg_shift[21:16];   // decoded by the top level when SHIFTCFG is written
  wire [5:0] pull_th   = cfg_shift[27:22];
  wire [4:0] lc_pin    = cfg_lc[25:21];
  wire       lc_diff   = cfg_lc[20];
  wire       lc_crctap = cfg_lc[26];

`ifdef TESSERA_FPGA
  // Decoded copies of PINCFG, written on the same edge as cfg_pin.
  reg  [23:0] out_oh, in_oh;                             // one-hot OUT_BASE, IN_BASE
  reg  [23:0] out_mask, set_mask;                        // pins of the OUT and SET groups
  always @(posedge clk) begin
    if (!rst_n) begin                                    // cfg_pin = 0
      out_oh   <= 24'd1;
      in_oh    <= 24'd1;
      out_mask <= 24'd0;
      set_mask <= 24'd0;
    end else begin
      out_oh   <= 24'd1 << cfg_pin_d[4:0];
      in_oh    <= 24'd1 << cfg_pin_d[14:10];
      out_mask <= shl24(mask24({1'b0, cfg_pin_d[9:5]}), cfg_pin_d[4:0]);
      set_mask <= shl24(mask24({3'd0, cfg_pin_d[22:20]}), cfg_pin_d[19:15]);
    end
  end
`endif

  // ---------------- state ----------------
  reg [4:0]    dcnt;
  reg [31:0]   x, y, isr, osr, t, stamp;
  // Jump conditions on X and Y, kept as flags written together with X and Y (18 Dec 2026):
  // the 32-bit compares then sit before the X/Y flops instead of on the jump -> fetch address
  // -> SRAM path, which was the chip's critical path (slow-corner slack +0.77 ns, then -2.15 ns
  // after an unrelated change moved the placement). Same values every cycle: no ISA change.
  reg          x_zero, y_zero, x_ne_y;
`ifdef TESSERA_FPGA
  // FPGA build (Vaaman): the jump conditions come straight from the X/Y flops instead. On the
  // Trion every one of Efinity's worst 60 MHz paths ended at these flags, after the deep X/Y
  // next-value logic (20 Dec 2026, fpga/vaaman/efinity/timing-closure-2026-12-20.md), while the
  // compare from flops is a few LUTs. Same value in every cycle as the flags (the flags are
  // (x_n == 0) etc. registered with X and Y), so behaviour, ISA and golden model are the same;
  // the RTL tests and lockstep run on both forms (test/Makefile FPGA=yes). The flags are then
  // unused and removed by synthesis.
  wire         j_xz = (x == 32'd0);
  wire         j_yz = (y == 32'd0);
  wire         j_ne = (x != y);
  wire         _unused_flags = &{x_zero, y_zero, x_ne_y, 1'b0};
`else
  wire         j_xz = x_zero;
  wire         j_yz = y_zero;
  wire         j_ne = x_ne_y;
`endif
  reg [5:0]    isr_cnt, osr_cnt;
  reg [23:0]   pout, poe;
  reg          lc_en;
  reg          rx_en;
  reg          edge_prev;
  reg          stalled;
  reg          rx_drop;     // sticky: a non-blocking PUSH met a full RX FIFO and its word was lost
  reg          rx_drop_c;
  // ld in flight: ld_b = its word is on `instr`, ld_c = its word is in IR (write back now)
  reg          ld_b, ld_c;
  reg [1:0]    ld_dst;      // 0 x, 1 y, 2 isr, 3 osr
  reg          ld_byte;
  reg [1:0]    ld_sel;

  // ---------------- local pin synchronizer stage 2 ----------------
`ifdef TESSERA_FPGA
  // Keep one copy per engine: Efinity merged them, so one engine's flops drove another engine.
  (* syn_preserve = "true" *) reg  [7:0]  ui_s2, uio_s2;
`else
  reg  [7:0]  ui_s2, uio_s2;
`endif
  always @(posedge clk) begin
    if (!rst_n) begin
      ui_s2  <= 8'd0;
      uio_s2 <= 8'd0;
    end else begin
      ui_s2  <= pins_s1[7:0];
      uio_s2 <= pins_s1[23:16];
    end
  end
  wire [23:0] pins_in = {uio_s2, pins_s1[15:8], ui_s2};

  // ---------------- local timebase ----------------
  // Each engine keeps its own copy of the 32-bit timebase. All copies reset on the same edge and
  // count the same clock, so they are always equal; this removes a 32-bit bus across the die.
  wire [31:0] now;
  timebase u_tb (.clk(clk), .rst_n(rst_n), .now(now));

  wire [31:0] rx_rdata, status, crc_result;

  // ---------------- FIFOs ----------------
  wire        tx_full, tx_empty, rx_full, rx_empty;
  wire [1:0]        tx_count;
  wire [RXF_AW:0]   rx_count;
  // STATUS keeps its 3-bit RX count field: it saturates at 7 (the host status byte still says "has data")
  wire [2:0]        rx_count_sat = (rx_count > 7) ? 3'd7 : rx_count[2:0];
  wire [31:0] tx_dout;
  reg         tx_pop_c, rx_push_c;
  reg  [31:0] rx_din_c;
  wire        commit;

  fifo #(.WIDTH(32), .AW(1)) u_txf (
      .clk(clk), .rst_n(rst_n), .push(tx_push), .din(tx_wdata), .pop(tx_pop_c & commit), .clr(flush),
      .dout(tx_dout), .full(tx_full), .empty(tx_empty), .count(tx_count));
  fifo #(.WIDTH(32), .AW(RXF_AW), .LAND(1)) u_rxf (
      .clk(clk), .rst_n(rst_n), .push(rx_push_c & commit), .din(rx_din_c), .pop(rx_pop), .clr(flush),
      .dout(rx_rdata), .full(rx_full), .empty(rx_empty), .count(rx_count));

  assign fifo_flags = {~tx_full, ~rx_empty};

  // ---------------- CRC and line coder ----------------
  // bit count of the current instruction (OUT/IN n field, 0 means 32)
  // instruction register and its pre-decoded fields (loaded from memory, see "pipeline" below)
  reg  [31:0] ir;
  reg  [5:0]  ir_n, ir_nc;          // n (1-32) and 32 - n
  reg  [31:0] ir_nmask;             // low n bits set
`ifdef TESSERA_FPGA
  reg  [31:0] ir_nc_oh;             // 32 - n, one-hot
`endif
  reg  [4:0]  ir_widx;              // WAIT gpio/pin: absolute index into vpins (pin = IN_BASE + idx)
  reg         ir_wzero;             // WAIT pin past pin 23: reads 0
  reg  [15:0] ir_oh;                // opcode one-hot (bit k = opcode k; reserved 16-31 = none)
  reg  [8:0]  ir_src;               // source one-hot: pins x y isr osr now crc stamp, IN line
  reg  [7:0]  ir_f3;                // ir[21:19] one-hot: destination, condition, ALU operation
  reg  [AW-1:0] ir_pc, fpc;
  reg         ir_v, fv;
  wire [5:0]  n     = ir_n;
  reg         crc_init_c, crc_load_c, lc_push_c, lc_flush_c, lc_en_c;
  reg         rx_en_c, rx_clr_c, rx_take_c;
  wire [31:0] rx_buf;
  wire [5:0]  rx_cnt;
  wire        rx_active, rx_eof, rx_err, rx_tap_valid, rx_tap_bit;
  wire [4:0]  rx_pin  = cfg_lcdiv[20:16];
  wire        rx_crc  = cfg_lcdiv[26];
  reg  [31:0] ser_data;
  wire        crc_busy, lc_can_push, lc_line, lc_idle, lc_tap_valid, lc_tap_bit;

  crc_unit u_crc (
      .clk(clk), .rst_n(rst_n), .poly(cfg_crc_poly), .init_val(cfg_crc_init), .cfg(cfg_crc_cfg),
`ifdef TESSERA_FPGA
      .cfg_d(cfg_crc_d),
`endif
      .xorout(cfg_crc_xor), .init_p(crc_init_c & commit), .use_tap(lc_crctap),
      .tap_valid(rx_crc ? rx_tap_valid : lc_tap_valid), .tap_bit(rx_crc ? rx_tap_bit : lc_tap_bit),
      .load(crc_load_c & commit),
      .ldata(ser_data), .ln(n), .busy(crc_busy), .result(crc_result));

  linecoder u_lc (
      .clk(clk), .rst_n(rst_n), .en(lc_en), .flush((lc_flush_c & commit) | flush), .cfg(cfg_lc),
      .div(cfg_lcdiv[15:0]), .push(lc_push_c & commit), .pdata(ser_data), .pn(n),
      .can_push(lc_can_push), .line(lc_line), .idle(lc_idle),
      .tap_valid(lc_tap_valid), .tap_bit(lc_tap_bit));

  linedec u_rx (
      .clk(clk), .rst_n(rst_n), .en(rx_en), .clr((rx_clr_c & commit) | flush), .lccfg(cfg_lc),
      .div(cfg_lcdiv[15:0]), .rxcfg(cfg_lcdiv[31:16]),
      .din((rx_pin <= 5'd23) ? pins_in[rx_pin] : 1'b0),
      .take(rx_take_c & commit), .tn(n), .rbuf(rx_buf), .rcnt(rx_cnt), .active(rx_active),
      .eof(rx_eof), .err(rx_err), .tap_valid(rx_tap_valid), .tap_bit(rx_tap_bit));

  // virtual pins 24-31 for WAIT gpio and JMP pin: internal status
  wire [31:0] vpins = {1'b0, tx_empty, crc_busy, lc_idle, (rx_cnt != 6'd0), rx_active, rx_err,
                       rx_eof, pins_in};

  // ---------------- decode ----------------
  // one-hot opcode flags, decoded when IR loads (keeps opcode decode off the execute paths)
  wire        is_in  = ir_oh[OH_IN];
  wire        is_out = ir_oh[OH_OUT];
  wire        is_alu = ir_oh[OH_ALU];
  wire [4:0]  ds    = ir[26:22];
  wire [15:0] imm16 = ir[15:0];
  wire [31:0] nmask = ir_nmask;

  wire [2:0]  dbits = 3'd5 - sbits;
  wire [4:0]  side_val  = ds >> dbits;
  wire [4:0]  delay_val = ds & ((5'd1 << dbits) - 5'd1);
  wire [23:0] side_mask = shl24(mask24({3'd0, sbits}), side_base);
  wire [23:0] side_pins = shl24({19'd0, side_val}, side_base);

  wire        exec = enable & ir_v & (dcnt == 5'd0);

`ifdef TESSERA_FPGA
  wire [23:0] pins_view = shr24_oh(pins_in, in_oh);
`else
  wire [23:0] pins_view = shr24(pins_in, in_base);
`endif
  wire        pull_due  = autopull & (osr_cnt >= pull_th);

  reg         stall, jump, cond;
  reg [AW-1:0] target;
  reg [31:0]  x_n, y_n, isr_n, osr_n, t_n;
  reg [5:0]   isrc_n, osrc_n;
  reg [23:0]  pout_n, poe_n;
  reg [7:0]   evs_c, evc_c;
  reg [31:0]  odata, ordered, src_v, alu_b;
  reg [5:0]   osrc_eff, isrc_tmp;
  reg [31:0]  isr_sh;
  reg         wv;
  reg [23:0]  m24;
  reg         pw_en, pw_dir;
  reg [4:0]   pw_base;
  reg [5:0]   pw_count;
  reg [23:0]  pw_data;
  reg [31:0]  alu_a, alu_r;

  assign commit = exec & ~stall;

  // waitt's test "now - T < 0" (signed) kept as a flag, t_early, written with T: the 32-bit
  // subtraction moves in front of the flop instead of sitting on the stall -> commit -> fetch
  // path (FPGA timing, 20 Dec 2026; same idea as x_zero / y_zero). now always steps by 1, so the
  // flag for the next cycle is (now + 1 - T') < 0 with T' the value T is about to take.
  wire [31:0] now1      = now + 32'd1;
  wire [31:0] early_new = now1 - t_n;
  wire [31:0] early_old = now1 - t;
  reg         t_early;
  always @(posedge clk) begin
    if (!rst_n)       t_early <= 1'b0;                 // T = 0, now = 0
    else if (restart) t_early <= now1[31];             // T = 0
    else if (commit)  t_early <= early_new[31];
    else              t_early <= early_old[31];
  end

  // ---------------- data memory (ISA v1) ----------------
  // Byte address = base register (x, y or none) OR the immediate, so a table that starts on a
  // multiple of its own size needs no adder in front of the memory's address pins.
  wire        is_ld    = ir_oh[OH_LD];
  wire        is_st    = ir_oh[OH_ST];
  wire        is_mem   = is_ld | is_st;
  wire        m_x      = (ir[21:20] == 2'd1);           // base: 0 none, 1 x, 2 y, 3 configuration
  wire        m_y      = (ir[21:20] == 2'd2);
  wire        m_cfg    = is_st & (ir[21:20] == 2'd3);
  wire        m_byte   = ir[19];
  wire        m_inc    = ir[18];                        // base register + 1 afterwards (low 10 bits)
  wire [9:0]  m_reg    = (x[9:0] & {10{m_x}}) | (y[9:0] & {10{m_y}});
  wire [9:0]  m_baddr  = m_byte ? (m_reg | ir[9:0]) : {m_reg[7:0] | ir[7:0], 2'b00};
  // wait for the host's use of the port, and (st of the CRC) for the CRC unit, as MOV does
  wire        m_stall  = host_wr | (is_st & (ir[16:14] == 3'd6) & crc_busy);
  wire        mem_go   = exec & is_mem & ~m_stall;      // = commit of an ld or st
  assign st_mem  = mem_go & is_st & ~m_cfg;
  assign st_cfg  = mem_go & m_cfg;
  assign st_off  = ir[3:0];
  assign st_ben  = m_byte ? (4'd1 << m_baddr[1:0]) : 4'hF;
  wire [31:0] ld_val   = !ld_byte ? ir :
                         {24'd0, ld_sel[1] ? (ld_sel[0] ? ir[31:24] : ir[23:16])
                                           : (ld_sel[0] ? ir[15:8]  : ir[7:0])};

  // ---------------- shared datapath (area/routing, 15 Dec 2026) ----------------
  // An instruction is only one of IN / OUT / ALU, so they share two shifters:
  //   A: right shift (IN, OUT, ALU shl/shr; shift-left = right shift of the bit-reversed value)
  //   B: left shift by 32-n (IN's new bits, OUT's left-mode data)
  // Source of IN, MOV and ST. The select is one flop per source (ir_src, decoded while IR loads):
  // decoded from the field in this cycle, it was the start of every failing path at the slow
  // corner (22 Dec 2026, 52.2 MHz: two weak gates on long wires took 5.4 ns before the mux).
  wire [31:0] src_w = ({32{ir_src[0]}} & {8'd0, pins_view}) | ({32{ir_src[1]}} & x) |
                      ({32{ir_src[2]}} & y)          | ({32{ir_src[3]}} & isr) |
                      ({32{ir_src[4]}} & osr)        | ({32{ir_src[5]}} & now) |
                      ({32{ir_src[6]}} & crc_result) | ({32{ir_src[7]}} & stamp) |
                      ({32{ir_src[8]}} & rx_buf);                     // IN line: decoded bits
  assign st_data = m_byte ? {4{src_w[7:0]}} : src_w;    // same source list as MOV (ir[16:14])
  wire [31:0] osr_eff_w  = (pull_due && !tx_empty) ? tx_dout : osr;
  wire [5:0]  osrc_eff_w = (pull_due && !tx_empty) ? 6'd0 : osr_cnt;
  wire [31:0] osr_s_w    = out_right ? osr_eff_w : rev32(osr_eff_w);
  wire [31:0] ordered_w  = osr_s_w & nmask;            // OUT data in wire order
  wire [31:0] idata_w    = src_w & nmask;               // IN data
  wire [31:0] isr_s_w    = in_right ? isr : rev32(isr);
  wire [31:0] alu_in     = ir[18] ? y : x;
  wire [31:0] alu_src    = ir_f3[5] ? rev32(alu_in) : alu_in;
  wire [31:0] sha_in     = is_out ? osr_s_w : is_in ? isr_s_w : alu_src;
  wire [5:0]  sha_amt    = is_alu ? {1'b0, imm16[4:0]} : n;
  wire [31:0] sha_out    = sha_in >> sha_amt;
  wire [31:0] shb_out    = (is_in ? idata_w : ordered_w) << ir_nc;
  wire [31:0] alu_sh     = ir_f3[5] ? rev32(sha_out) : sha_out;

  always @(*) begin
    stall      = 1'b0;
    jump       = 1'b0;
    cond       = 1'b0;
    target     = ir[AW-1:0];
    x_n        = x;
    y_n        = y;
    isr_n      = isr;
    osr_n      = osr;
    t_n        = t;
    isrc_n     = isr_cnt;
    osrc_n     = osr_cnt;
    pout_n     = pout;
    poe_n      = poe;
    evs_c      = 8'd0;
    evc_c      = 8'd0;
    tx_pop_c   = 1'b0;
    rx_push_c  = 1'b0;
    rx_drop_c  = 1'b0;
    rx_din_c   = isr;
    crc_init_c = 1'b0;
    crc_load_c = 1'b0;
    lc_push_c  = 1'b0;
    lc_flush_c = 1'b0;
    lc_en_c    = lc_en;
    rx_en_c    = rx_en;
    rx_clr_c   = 1'b0;
    rx_take_c  = 1'b0;
    osrc_eff   = osr_cnt;
    odata      = 32'd0;
    ordered    = 32'd0;
    src_v      = 32'd0;
    // second operand: the immediate, or (ISA v1) the other scratch register
    alu_b      = !ir[17] ? {16'd0, imm16} : ir[18] ? x : y;
    isr_sh     = isr;
    isrc_tmp   = isr_cnt;
    wv         = 1'b0;
    m24        = 24'd0;
    pw_en      = 1'b0;
    pw_dir     = 1'b0;
    pw_base    = out_base;
    pw_count   = {1'b0, out_count};
    pw_data    = 24'd0;
    alu_a      = 32'd0;
    alu_r      = 32'd0;

    src_v = src_w;                                       // shared source mux (IN and MOV)

    (* parallel_case *)
    case (1'b1)                                        // one-hot: at most one flag is set
      ir_oh[OH_JMP]: begin                                      // always refetches: 2 cycles taken or not
        (* parallel_case *)
        case (1'b1)                                    // f3, one-hot
          ir_f3[0]: cond = 1'b1;
          ir_f3[1]: cond = j_xz;
          ir_f3[2]: begin cond = ~j_xz; x_n = x - 1'b1; end
          ir_f3[3]: cond = j_yz;
          ir_f3[4]: begin cond = ~j_yz; y_n = y - 1'b1; end
          ir_f3[5]: cond = j_ne;
          ir_f3[6]: cond = vpins[jmp_pin];
          default: cond = (osr_cnt < pull_th);
        endcase
        jump   = 1'b1;
        target = cond ? ir[AW-1:0] : ir_pc + 1'b1;
      end

      ir_oh[OH_WAIT]: begin
        case (ir[20:18])
          3'd0,
          3'd1:    wv = ir_wzero ? 1'b0 : vpins[ir_widx];   // index pre-computed when IR loaded
          3'd2:    wv = evt_in[ir[2:0]];
          3'd3:    wv = lc_idle;
          3'd4:    wv = ~crc_busy;
          3'd5:    wv = ~tx_empty;
          default: wv = 1'b0;
        endcase
        stall = (wv != ir[21]);
      end

      ir_oh[OH_WAITT]: begin
        if (t_early) stall = 1'b1;                     // now - T < 0 (signed), from a flag
        else t_n = t + {16'd0, imm16};
      end

      ir_oh[OH_IN]: begin
        if (ir_f3[7]) begin                          // IN line: wait for n bits, or a partial
          if (rx_cnt >= n || (rx_eof && rx_cnt != 6'd0)) rx_take_c = 1'b1;   // frame at its end
          else stall = 1'b1;
        end
        isr_sh   = in_right ? (sha_out | shb_out) : (rev32(sha_out) | idata_w);
        isrc_tmp = sat32({1'b0, isr_cnt} + {1'b0, n});
        if (autopush && isrc_tmp >= push_th) begin
          if (rx_full) stall = 1'b1;
          else begin
            rx_push_c = 1'b1;
            rx_din_c  = isr_sh;
            isr_n     = 32'd0;
            isrc_n    = 6'd0;
          end
        end else begin
          isr_n  = isr_sh;
          isrc_n = isrc_tmp;
        end
      end

      ir_oh[OH_OUT]: begin
        if (pull_due) begin
          if (tx_empty) stall = 1'b1;
          else tx_pop_c = 1'b1;
        end
        osrc_eff = osrc_eff_w;
        osr_n    = out_right ? sha_out : rev32(sha_out);
        ordered  = ordered_w;                          // wire order: bit 0 first
        odata    = out_right ? ordered_w : rev32(shb_out);
        osrc_n = sat32({1'b0, osrc_eff} + {1'b0, n});
        (* parallel_case *)
        case (1'b1)                                    // f3, one-hot
          ir_f3[0]: begin pw_en = 1'b1; pw_data = odata[23:0]; end
          ir_f3[1]: x_n = odata;
          ir_f3[2]: y_n = odata;
          ir_f3[4]: begin pw_en = 1'b1; pw_dir = 1'b1; pw_data = odata[23:0]; end
          ir_f3[5]: begin jump = 1'b1; target = odata[AW-1:0]; end
          ir_f3[6]: begin
            if (crc_busy) stall = 1'b1;
            else crc_load_c = 1'b1;
          end
          ir_f3[7]: begin
            if (!lc_can_push) stall = 1'b1;
            else lc_push_c = 1'b1;
          end
          default: ;
        endcase
      end

      ir_oh[OH_PUSH]: begin
        if (!(ir[21] && isr_cnt < push_th)) begin
          if (rx_full && ir[20]) stall = 1'b1;
          else begin
            rx_push_c = ~rx_full;
            rx_drop_c = rx_full;                         // non-blocking and full: the word is lost
            rx_din_c  = isr;
            isr_n     = 32'd0;
            isrc_n    = 6'd0;
          end
        end
      end

      ir_oh[OH_PULL]: begin
        if (!(ir[21] && osr_cnt < pull_th)) begin
          if (tx_empty) begin
            if (ir[20]) stall = 1'b1;
            else begin
              osr_n  = x;
              osrc_n = 6'd0;
            end
          end else begin
            tx_pop_c = 1'b1;
            osr_n    = tx_dout;
            osrc_n   = 6'd0;
          end
        end
      end

      ir_oh[OH_MOV]: begin
        if (ir[16:14] == 3'd6 && crc_busy) stall = 1'b1;
        case (ir[18:17])
          2'd1:    src_v = ~src_v;
          2'd2:    src_v = rev32(src_v);
          default: ;
        endcase
        (* parallel_case *)
        case (1'b1)                                    // f3, one-hot
          ir_f3[0]: begin pw_en = 1'b1; pw_data = src_v[23:0]; end
          ir_f3[1]: x_n = src_v;
          ir_f3[2]: y_n = src_v;
          ir_f3[3]: begin isr_n = src_v; isrc_n = 6'd0; end
          ir_f3[4]: begin osr_n = src_v; osrc_n = 6'd0; end
          ir_f3[5]: t_n = src_v;
          ir_f3[6]: begin pw_en = 1'b1; pw_dir = 1'b1; pw_data = src_v[23:0]; end
          default: begin jump = 1'b1; target = src_v[AW-1:0]; end
        endcase
      end

      ir_oh[OH_SET]: begin
        pw_base  = set_base;
        pw_count = {3'd0, set_count};
        pw_data  = {8'd0, imm16};
        (* parallel_case *)
        case (1'b1)                                    // f3, one-hot
          ir_f3[0]: pw_en = 1'b1;
          ir_f3[1]: x_n = {16'd0, imm16};
          ir_f3[2]: y_n = {16'd0, imm16};
          ir_f3[3]: begin pw_en = 1'b1; pw_dir = 1'b1; end
          ir_f3[4]: t_n = now + {16'd0, imm16};
          ir_f3[5]: x_n = {imm16, x[15:0]};
          ir_f3[6]: y_n = {imm16, y[15:0]};
          default: t_n = t + {16'd0, imm16};
        endcase
      end

      ir_oh[OH_ALU]: begin
        alu_a = ir[18] ? y : x;
        (* parallel_case *)
        case (1'b1)                                    // f3, one-hot
          ir_f3[0]:    alu_r = alu_a + alu_b;
          ir_f3[1]:    alu_r = alu_a - alu_b;
          ir_f3[2]:    alu_r = alu_a & alu_b;
          ir_f3[3]:    alu_r = alu_a | alu_b;
          ir_f3[4]:    alu_r = alu_a ^ alu_b;
          ir_f3[5],
          ir_f3[6]:    alu_r = alu_sh;                               // one shared shifter
          default: alu_r = alu_a;
        endcase
        if (ir[18]) y_n = alu_r;
        else           x_n = alu_r;
      end

      ir_oh[OH_STAMP]: begin
        isr_n  = stamp;
        isrc_n = 6'd32;
      end

      ir_oh[OH_CRC]: begin
        crc_init_c = 1'b1;
      end

      ir_oh[OH_LC]: begin
        if (ir[4]) begin                              // receiver: bit0 enable, bit1 clear
          rx_en_c  = ir[0];
          rx_clr_c = ir[1];
        end else begin                                   // transmitter: bit0 enable, bit1 flush
          lc_en_c    = ir[0];
          lc_flush_c = ir[1];
        end
      end

      ir_oh[OH_EVT]: begin
        if (ir[21]) evs_c[ir[2:0]] = 1'b1;
        else           evc_c[ir[2:0]] = 1'b1;
      end

      ir_oh[OH_LD],
      ir_oh[OH_ST]: begin                                // 3 cycles: see "data memory" above
        stall  = m_stall;
        jump   = 1'b1;                                   // the port carries the data address
        target = m_baddr[2 +: AW];
        if (ld_c) begin                                  // clock 3 of ld: IR holds the word
          case (ld_dst)
            2'd0:    x_n = ld_val;
            2'd1:    y_n = ld_val;
            2'd2:    begin isr_n = ld_val; isrc_n = 6'd0; end
            default: begin osr_n = ld_val; osrc_n = 6'd0; end
          endcase
        end else if (m_inc) begin
          if (m_x) x_n[9:0] = x[9:0] + 1'b1;
          if (m_y) y_n[9:0] = y[9:0] + 1'b1;
        end
      end

      default: ;
    endcase

    // single pin-write path (OUT/MOV/SET to pins or pindirs)
    m24 = shl24(mask24(pw_count), pw_base);
    if (pw_en) begin
      if (pw_dir) poe_n  = (poe  & ~m24) | (shl24(pw_data, pw_base) & m24);
      else        pout_n = (pout & ~m24) | (shl24(pw_data, pw_base) & m24);
    end

    // serial data for CRC / line coder is the OUT data in wire order. The bit count goes
    // straight from the instruction (wire n) so lc_can_push never depends on this block.
    ser_data = ordered;

  end

`ifdef TESSERA_FPGA
  // ---------------- pin writes, FPGA form ----------------
  // Same function as pout_n / poe_n / pout_next in the ASIC form, arranged for the Trion, where
  // every one of the worst 60 MHz paths ended at pout or poe (21 Dec 2026,
  // fpga/vaaman/efinity/timing-closure-60mhz.md): two shifters in series, then the late selects.
  // Here each source has its own shifter, shift amounts are one-hot flops, and `commit` (after
  // `stall`, the latest signal) drives only the last 2:1 select.

  reg  [31:0] mv_reg;                                    // MOV sources that are plain registers
  always @(*) begin
    case (ir[16:14])
      3'd1:    mv_reg = x;
      3'd2:    mv_reg = y;
      3'd3:    mv_reg = isr;
      3'd4:    mv_reg = osr;
      3'd5:    mv_reg = now;
      default: mv_reg = stamp;
    endcase
  end
  wire        is_mov   = ir_oh[OH_MOV];
  wire        is_set   = ir_oh[OH_SET];
  wire        mv_pins  = is_mov & (ir[16:14] == 3'd0);
  wire        mv_crc   = is_mov & (ir[16:14] == 3'd6);
  wire        mv_other = is_mov & (ir[16:14] != 3'd0) & (ir[16:14] != 3'd6);

  // pull_due with an empty TX FIFO stalls, so tx_empty does not matter here.
  wire [23:0] od_osr   = out24(osr,     out_right, ir_nmask[23:0], ir_nc_oh);
  wire [23:0] od_txf   = out24(tx_dout, out_right, ir_nmask[23:0], ir_nc_oh);
  wire [23:0] pd_out   = shl24_oh(pull_due ? od_txf : od_osr, out_oh);
  wire [23:0] pd_reg   = shl24_oh(mov24(mv_reg, ir[18:17]), out_oh);
  wire [23:0] pd_pins  = shl24_oh(mov24({8'd0, pins_view}, ir[18:17]), out_oh);
  wire [23:0] pd_crc   = shl24_oh(mov24(crc_result, ir[18:17]), out_oh);
  wire [23:0] pd_set   = shl24({8'd0, imm16}, set_base);
  wire [23:0] pd       = (pd_out  & {24{is_out}})  | (pd_reg & {24{mv_other}}) |
                         (pd_pins & {24{mv_pins}}) | (pd_crc & {24{mv_crc}}) | (pd_set & {24{is_set}});

  wire        wr_out   = ((is_out | is_mov | is_set) & ir_f3[0]);
  wire        wr_oe    = (is_out & ir_f3[4]) | (is_mov & ir_f3[6]) | (is_set & ir_f3[3]);
  wire [23:0] pw_mask  = is_set ? set_mask : out_mask;
  wire [23:0] pout_hit = pw_mask & ~side_mask & {24{wr_out}};      // side-set wins over a pin write
  wire [23:0] poe_hit  = pw_mask & {24{wr_oe}};
  wire [23:0] pout_alt = (pout & ~side_mask) | (side_pins & side_mask);
  // side-set applies whenever the instruction is presented, even while stalled
  wire [23:0] pout_next = (pout_alt & ~(pout_hit & {24{commit}})) | (pd & pout_hit & {24{commit}});
  wire [23:0] poe_next  = (poe & ~poe_hit) | (pd & poe_hit);       // written only on commit
  wire        _unused_pw = &{pout_n, poe_n, cfg_pin_d[31:23], 1'b0};
`endif

  // ---------------- pipeline: fetch and IR ----------------
  // IR frees when empty, or when its instruction commits without a redirect (the next
  // instruction then waits in IR through the delay cycles, as before the pipeline).
  wire redirect = commit & jump;
  wire ir_free  = ~ir_v | (commit & ~jump);
  wire take     = enable & ir_free & fv;
  // Fetch address (timing-critical: ends at the SRAM address pins). Same function as
  //   redirect ? target : take ? fpc + 1 : fpc
  // but written so `stall` (the deepest signal) only drives the last 2:1 select.
  wire [AW-1:0] a_next = fpc + 1'b1;
  wire [AW-1:0] a_go   = jump ? target : (fv ? a_next : fpc);    // the IR instruction commits
  wire [AW-1:0] a_idle = (enable & ~ir_v & fv) ? a_next : fpc;  // nothing executes this cycle
  always @(*) begin
    if (exec) fetch_addr = stall ? fpc : a_go;          // stalled: memory re-reads the same word
    else      fetch_addr = a_idle;
  end
  wire [5:0] fill_n = (instr[4:0] == 5'd0) ? 6'd32 : {1'b0, instr[4:0]};
  wire       fill_in  = (instr[31:27] == OH_IN[4:0]);                 // IN: source in f3, others [16:14]
  wire [2:0] fill_src = fill_in ? instr[21:19] : instr[16:14];
  wire [7:0] fill_soh = 8'd1 << fill_src;
  wire       fill_pin = (instr[20:18] == 3'd1);                       // WAIT src = pin (IN_BASE-relative)
  wire [5:0] fill_sum = {1'b0, in_base} + {1'b0, instr[4:0]};

`ifndef TESSERA_FPGA
  // side-set applies whenever the instruction is presented, even while stalled
  wire [23:0] pout_base = commit ? pout_n : pout;
  wire [23:0] pout_next = (sbits != 3'd0) ? ((pout_base & ~side_mask) | (side_pins & side_mask)) : pout_base;
`endif

  // ---------------- state update ----------------
  always @(posedge clk) begin
    if (!rst_n) begin
      fpc       <= {AW{1'b0}};
      fv        <= 1'b0;
      ir        <= 32'd0;
      ir_n      <= 6'd32;
      ir_nc     <= 6'd0;
      ir_nmask  <= 32'hFFFF_FFFF;
`ifdef TESSERA_FPGA
      ir_nc_oh  <= 32'd1;
`endif
      ir_pc     <= {AW{1'b0}};
      ir_v      <= 1'b0;
      ir_widx   <= 5'd0;
      ir_wzero  <= 1'b0;
      ir_oh     <= 16'd1;                                 // ir = 0 decodes as jmp
      ir_src    <= 9'd1;
      ir_f3     <= 8'd1;
      dcnt      <= 5'd0;
      x         <= 32'd0;
      y         <= 32'd0;
      x_zero    <= 1'b1;
      y_zero    <= 1'b1;
      x_ne_y    <= 1'b0;
      isr       <= 32'd0;
      osr       <= 32'd0;
      t         <= 32'd0;
      stamp     <= 32'd0;
      isr_cnt   <= 6'd0;
      osr_cnt   <= 6'd32;
      pout      <= 24'd0;
      poe       <= 24'd0;
      lc_en     <= 1'b0;
      rx_en     <= 1'b0;
      edge_prev <= 1'b0;
      stalled   <= 1'b0;
      rx_drop   <= 1'b0;
      ld_b      <= 1'b0;
      ld_c      <= 1'b0;
      ld_dst    <= 2'd0;
      ld_byte   <= 1'b0;
      ld_sel    <= 2'd0;
      evt_set   <= 8'd0;
      evt_clr   <= 8'd0;
    end else begin
      evt_set   <= 8'd0;
      evt_clr   <= 8'd0;
      edge_prev <= (edge_pin <= 5'd23) ? pins_in[edge_pin] : 1'b0;
      if (((edge_pin <= 5'd23) ? pins_in[edge_pin] : 1'b0) != edge_prev) stamp <= now;

      if (restart) begin
        fpc     <= {AW{1'b0}};
        fv      <= 1'b0;
        ir_v    <= 1'b0;
        dcnt    <= 5'd0;
        x       <= 32'd0;
        y       <= 32'd0;
        x_zero  <= 1'b1;
        y_zero  <= 1'b1;
        x_ne_y  <= 1'b0;
        isr     <= 32'd0;
        osr     <= 32'd0;
        t       <= 32'd0;
        isr_cnt <= 6'd0;
        osr_cnt <= 6'd32;
        lc_en   <= 1'b0;
        rx_en   <= 1'b0;
        stalled <= 1'b0;
        rx_drop <= 1'b0;
        ld_b    <= 1'b0;
        ld_c    <= 1'b0;
      end else begin
        // A host write steals the memory port, and so does a committing ld or st: fpc then keeps
        // the address of the next instruction, which is fetched again.
        fpc     <= mem_go ? fpc : fetch_addr;
        fv      <= enable & ~imem_wr & ~mem_go;
        ld_b    <= mem_go & is_ld;
        ld_c    <= ld_b;
        if (mem_go) begin
          ld_dst  <= ir[15:14];
          ld_byte <= m_byte;
          ld_sel  <= m_baddr[1:0];
        end
        if (redirect) begin
          ir_v <= 1'b0;
        end else if (ld_b) begin
          ir   <= instr;                               // the loaded word, not an instruction
        end else if (take) begin
          ir       <= instr;
          ir_n     <= fill_n;
          ir_nc    <= 6'd32 - fill_n;
          ir_nmask <= 32'hFFFF_FFFF >> (6'd32 - fill_n);
`ifdef TESSERA_FPGA
          ir_nc_oh <= 32'd1 << (6'd32 - fill_n);
`endif
          ir_pc    <= fpc;
          ir_v     <= 1'b1;
          ir_widx  <= fill_pin ? fill_sum[4:0] : instr[4:0];
          ir_oh    <= instr[31] ? 16'd0 : (16'd1 << instr[30:27]);
          ir_f3    <= 8'd1 << instr[21:19];
          ir_src   <= {fill_in & fill_soh[7], ~fill_in & fill_soh[7], ~fill_in & fill_soh[6],
                       fill_soh[5:0]};
          ir_wzero <= fill_pin & ((instr[4:0] > 5'd23) | (fill_sum > 6'd23));
        end else if (ir_free) begin
          ir_v <= 1'b0;
        end
        stalled <= exec & stall;
        if (exec) begin
          pout <= pout_next;
          if (commit) begin
`ifdef TESSERA_FPGA
            poe     <= poe_next;
`else
            poe     <= poe_n;
`endif
            t       <= t_n;
            lc_en   <= lc_en_c;
            rx_en   <= rx_en_c;
            if (rx_drop_c) rx_drop <= 1'b1;
            dcnt    <= delay_val;
            evt_set <= evs_c;
            evt_clr <= evc_c;
          end
        end else if (enable && ir_v && dcnt != 5'd0) begin   // the bubble after a redirect does not count
          dcnt <= dcnt - 1'b1;
        end
        // The data registers: written by a committing instruction, and by an ld two clocks after
        // it committed (never both: IR holds no instruction then).
        if (commit | ld_c) begin
          x       <= x_n;
          y       <= y_n;
          x_zero  <= (x_n == 32'd0);
          y_zero  <= (y_n == 32'd0);
          x_ne_y  <= (x_n != y_n);
          isr     <= isr_n;
          osr     <= osr_n;
          isr_cnt <= isrc_n;
          osr_cnt <= osrc_n;
        end
      end
    end
  end

  // ---------------- outputs ----------------
  wire [4:0]  lc_pin2 = (lc_pin >= 5'd23) ? 5'd0 : lc_pin + 1'b1;
  wire [23:0] lc_m1   = (lc_pin <= 5'd23) ? (24'd1 << lc_pin) : 24'd0;
  wire [23:0] lc_m2   = lc_diff ? (24'd1 << lc_pin2) : 24'd0;
  wire [23:0] lc_mask = lc_en ? (lc_m1 | lc_m2) : 24'd0;
  wire [23:0] lc_val  = (lc_line ? lc_m1 : 24'd0) | (lc_line ? 24'd0 : lc_m2);

  always @(*) begin
    pins_out = (pout & ~lc_mask) | (lc_val & lc_mask);
    pins_oe  = poe | lc_mask;
  end

  assign status = {3'd0, rx_drop, rx_cnt, rx_err, rx_eof, rx_active, lc_en, rx_count_sat, 1'b0, tx_count,
                   crc_busy, lc_idle, stalled, ir_v,
                   {(8 - AW){1'b0}}, ir_pc};
  always @(*) begin
    case (rd_reg)
      4'h1:    rd_data = rx_rdata;
      4'h2:    rd_data = status;
      4'h0:    rd_data = now;                 // TIMEBASE (global register 0x02)
      4'hE:    rd_data = crc_result;
      4'hF:    rd_data = x;
      default: rd_data = 32'd0;
    endcase
  end

  wire _unused = &{early_new[30:0], early_old[30:0], cfg_lcdiv[31:27], cfg_lcdiv[25:21], cfg_shift[31:28], cfg_shift[15:4], cfg_pin[31:28], cfg_side[31:13],
                   tx_full, rx_empty, ir[31:27], m_baddr, 1'b0};   // ir[31:27]: kept for debug/lockstep, decoded into ir_oh

endmodule
