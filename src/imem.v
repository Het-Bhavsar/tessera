/*
 * Copyright (c) 2026 Tessera authors
 * SPDX-License-Identifier: Apache-2.0
 *
 * Engine program memory, 2**AW words of 32 bits, synchronous read (data appears
 * the cycle after the address is presented, like the IHP SRAM macro).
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
      .A_ADDR(addr), .A_DIN(wdata), .A_DLY(1'b1), .A_DOUT(rdata), .A_BM({32{1'b1}}),
      .A_BIST_CLK(1'b0), .A_BIST_EN(1'b0), .A_BIST_MEN(1'b0), .A_BIST_WEN(1'b0),
      .A_BIST_REN(1'b0), .A_BIST_ADDR(8'd0), .A_BIST_DIN(32'd0), .A_BIST_BM(32'd0)
  );
  wire _unused = &{rst_n, 1'b0};
`else
  localparam DEPTH = 1 << AW;
  reg [31:0] mem [0:DEPTH-1];
  reg [31:0] q;
  assign rdata = q;

  // Program memory content is undefined until loaded, like an SRAM. The read
  // register is reset so the engine never sees X after reset.
  always @(posedge clk) begin
    if (we) mem[waddr] <= wdata;
  end
  always @(posedge clk) begin
    if (!rst_n) q <= 32'd0;
    else        q <= mem[raddr];
  end
`endif

endmodule
