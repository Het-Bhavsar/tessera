/*
 * Copyright (c) 2026 Tessera authors
 * SPDX-License-Identifier: Apache-2.0
 *
 * Engine memory (program and data), 2**AW words of 32 bits, one port, synchronous read (data
 * appears the cycle after the address is presented, like the IHP SRAM macro), byte writes.
 * Written by the host (IMEM_DATA) and, since 22 Dec 2026, by the engine itself (`st`).
 *
 * Default build: IHP RM_IHPSG13_1P_256x32_c2_bm_bist (AW must be 8).
 * With TESSERA_FLOP_IMEM (ASIC fallback, small AW) or TESSERA_FPGA (block RAM on the Vaaman),
 * a behavioural memory is used instead.
 * See docs/sram-integration.md. A host write takes the port for one cycle; the
 * engine refetches afterwards.
 */

`default_nettype none

module imem #(
    parameter AW = 5
) (
    input  wire          clk,
    input  wire          rst_n,
    input  wire          we,
    input  wire [3:0]    wben,        // byte enables of a write (bit 0 = bits 7:0)
    input  wire [AW-1:0] waddr,
    input  wire [31:0]   wdata,
    input  wire [AW-1:0] raddr,
    output wire [31:0]   rdata
);

`ifdef TESSERA_FPGA
  `define TESSERA_IMEM_BEHAVIOURAL
`elsif TESSERA_FLOP_IMEM
  `define TESSERA_IMEM_BEHAVIOURAL
`endif

`ifndef TESSERA_IMEM_BEHAVIOURAL
  wire [AW-1:0] addr = we ? waddr : raddr;
  RM_IHPSG13_1P_256x32_c2_bm_bist sram (
      .A_CLK(clk), .A_MEN(1'b1), .A_WEN(we), .A_REN(~we),
      .A_ADDR(addr), .A_DIN(wdata), .A_DLY(1'b1), .A_DOUT(rdata),
      .A_BM({{8{wben[3]}}, {8{wben[2]}}, {8{wben[1]}}, {8{wben[0]}}}),
      .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0), .A_BIST_WEN(1'b0),
      .A_BIST_REN(1'b0), .A_BIST_ADDR(8'd0), .A_BIST_DIN(32'd0), .A_BIST_BM(32'd0)
  );
  wire _unused = &{rst_n, 1'b0};
`else
  localparam DEPTH = 1 << AW;
  // four byte-wide memories, so byte writes map to block RAM without a read-modify-write
  reg [7:0]  mem0 [0:DEPTH-1];
  reg [7:0]  mem1 [0:DEPTH-1];
  reg [7:0]  mem2 [0:DEPTH-1];
  reg [7:0]  mem3 [0:DEPTH-1];
  reg [31:0] q;
  assign rdata = q;

  // Program memory content is undefined until loaded, like an SRAM. The read
  // register is reset so the engine never sees X after reset.
  always @(posedge clk) begin
    if (we && wben[0]) mem0[waddr] <= wdata[7:0];
    if (we && wben[1]) mem1[waddr] <= wdata[15:8];
    if (we && wben[2]) mem2[waddr] <= wdata[23:16];
    if (we && wben[3]) mem3[waddr] <= wdata[31:24];
  end
  always @(posedge clk) begin
    if (!rst_n) q <= 32'd0;
    else        q <= {mem3[raddr], mem2[raddr], mem1[raddr], mem0[raddr]};
  end
`endif

endmodule
