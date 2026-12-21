/*
 * Copyright (c) 2026 Tessera authors
 * SPDX-License-Identifier: Apache-2.0
 *
 * Test bench only (not part of the chip): the line coder's output wired straight into the
 * line decoder, both given the same LC_CFG. Used by atlas/atlas.cpp to run every possible
 * coding table through the real RTL. The two chip clocks can differ (div_tx, div_rx) to
 * model a far end whose clock is off.
 */

`default_nettype none

module lineloop (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        tx_en,
    input  wire        tx_flush,
    input  wire        rx_en,
    input  wire        rx_clr,
    input  wire [31:0] cfg,
    input  wire [15:0] div_tx,
    input  wire [15:0] div_rx,
    input  wire [15:0] rxcfg,
    input  wire        push,
    input  wire [31:0] pdata,
    input  wire [5:0]  pn,
    input  wire        take,
    input  wire [5:0]  tn,
    output wire        can_push,
    output wire        line,
    output wire        tx_idle,
    output wire [31:0] rbuf,
    output wire [5:0]  rcnt,
    output wire        active,
    output wire        eof,
    output wire        err
);

  wire tx_tap_valid, tx_tap_bit, rx_tap_valid, rx_tap_bit;

  linecoder u_tx (
      .clk(clk), .rst_n(rst_n), .en(tx_en), .flush(tx_flush), .cfg(cfg), .div(div_tx),
      .push(push), .pdata(pdata), .pn(pn), .can_push(can_push), .line(line), .idle(tx_idle),
      .tap_valid(tx_tap_valid), .tap_bit(tx_tap_bit));

  linedec u_rx (
      .clk(clk), .rst_n(rst_n), .en(rx_en), .clr(rx_clr), .lccfg(cfg), .div(div_rx),
      .rxcfg(rxcfg), .din(line), .take(take), .tn(tn), .rbuf(rbuf), .rcnt(rcnt),
      .active(active), .eof(eof), .err(err), .tap_valid(rx_tap_valid), .tap_bit(rx_tap_bit));

  wire _unused = &{tx_tap_valid, tx_tap_bit, rx_tap_valid, rx_tap_bit, 1'b0};

endmodule
