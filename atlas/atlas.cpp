// Copyright (c) 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
//
// Line Code Atlas, RTL part. Runs EVERY distinct coding the line coder can be given
// (K = 1..4 chips per bit, absolute or toggle mode, every table) through the real
// linecoder.v -> linedec.v and records which messages come back unchanged.
//
// For each coding: idle level 0/1 x receiver align 0/1 x start {none, a 0 bit, a 1 bit}
// = 12 set-ups, each with 9 messages of 32 bits (constant, alternating, random).
// A second pass repeats the best set-up with the sender's clock 5 % fast and 5 % slow.
//
// Output: one CSV line per coding on stdout. atlas/classify.py reads it.
// Usage: atlas [k_lo k_hi [part parts]]

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include "Vlineloop.h"
#include "verilated.h"

static Vlineloop *d;
static uint64_t clocks = 0;

static inline void tick() {
  d->clk = 0; d->eval();
  d->clk = 1; d->eval();
  clocks++;
}

// The 9 payloads. Bit 0 goes on the wire first.
static const uint32_t PAY[9] = {
    0x00000000u, 0xFFFFFFFFu, 0xAAAAAAAAu, 0x55555555u, 0xCCCCCCCCu,
    0x9E3779B9u, 0x7F4A7C15u, 0xF39CC060u, 0x5CEDC834u};

struct Result {
  bool pass;        // all 32 bits came back, in order, with no error flag
  int extra;        // bits decoded after the message, before end of frame (-1: not measured)
  bool end_err;     // error flag set by the time the frame ended
};

static Result run(uint32_t cfg, int idle, int align, uint32_t msg, int div_tx, int div_rx,
                  bool to_end) {
  const int k = ((cfg >> 16) & 3) + 1;
  d->cfg = cfg | (uint32_t)idle << 19;
  d->div_tx = div_tx;
  d->div_rx = div_rx;
  d->rxcfg = (uint16_t)(align << 5);          // eof_n = 0 -> 16 chips without an edge
  d->tx_en = 0; d->rx_en = 0; d->tx_flush = 0; d->rx_clr = 0;
  d->push = 0; d->take = 0; d->tn = 1; d->pn = 32; d->pdata = 0;
  d->rst_n = 0; tick(); tick();
  d->rst_n = 1;
  d->tx_flush = 1; tick(); d->tx_flush = 0;   // line goes to its idle level
  tick(); tick();
  d->rx_clr = 1; tick(); d->rx_clr = 0;       // receiver hunts for the first edge
  d->tx_en = 1; d->rx_en = 1;
  d->pdata = msg; d->pn = 32; d->push = 1; tick(); d->push = 0;

  const int limit = (32 * k + 24) * (div_tx > div_rx ? div_tx : div_rx) + 64;
  uint32_t got = 0;
  int n = 0;
  bool ok = true, err_at_32 = false, seen_eof = false;
  Result r = {false, -1, false};
  for (int t = 0; t < limit; t++) {
    d->take = 0;
    if (d->rcnt != 0) {
      int bit = d->rbuf & 1;
      if (n < 32) {
        if (bit != (int)(msg >> n & 1)) { r.pass = false; return r; }   // wrong bit: stop here
        got |= (uint32_t)bit << n;
        n++;
        if (n == 32) {
          err_at_32 = d->err;
          ok = (got == msg) && !err_at_32;
          if (!to_end || !ok) { r.pass = ok; return r; }
          r.extra = 0;
        }
      } else {
        r.extra++;
      }
      d->take = 1;
    }
    if (d->eof) {
      seen_eof = true;
      if (n < 32) { r.pass = false; return r; }   // frame ended early: a long run with no edge
      if (d->rcnt == 0) break;
    }
    tick();
  }
  r.pass = (n == 32) && ok;
  r.end_err = d->err;
  if (!seen_eof) r.extra = -1;
  return r;
}

int main(int argc, char **argv) {
  Verilated::commandArgs(argc, argv);
  int k_lo = 1, k_hi = 4, part = 0, parts = 1;
  if (argc >= 3) { k_lo = atoi(argv[1]); k_hi = atoi(argv[2]); }
  if (argc >= 5) { part = atoi(argv[3]); parts = atoi(argv[4]); }
  d = new Vlineloop;
  const int DIV = 4;

  for (int k = k_lo; k <= k_hi; k++) {
    const uint32_t kmask = (1u << k) - 1;
    const uint32_t ntab = 1u << (4 * k);
    for (int toggle = 0; toggle < 2; toggle++) {
      for (uint32_t idx = 0; idx < ntab; idx++) {
        if ((int)(idx % parts) != part) continue;
        // spread the 4 k-bit entries into the 16-bit table (unused chips are 0)
        uint32_t table = 0;
        for (int e = 0; e < 4; e++) table |= ((idx >> (k * e)) & kmask) << (4 * e);
        const uint32_t cfg = table | (uint32_t)(k - 1) << 16 | (uint32_t)toggle << 18;

        unsigned mask[12];
        int best = -1, best_score = -1;
        for (int c = 0; c < 12; c++) {
          const int idle = c & 1, align = (c >> 1) & 1, start = c >> 2;   // start: 0 none, 1 '0', 2 '1'
          unsigned m = 0;
          for (int p = 0; p < 9; p++) {
            uint32_t msg = PAY[p];
            if (start) msg = (msg << 1) | (uint32_t)(start - 1);
            if (run(cfg, idle, align, msg, DIV, DIV, false).pass) m |= 1u << p;
          }
          mask[c] = m;
          // prefer: most messages; then no start bit; then idle 0, align 0
          int score = __builtin_popcount(m) * 100 + (start == 0 ? 50 : 0) + (11 - c);
          if (score > best_score) { best_score = score; best = c; }
        }

        // second pass on the best set-up: clock off by 5 %, and what happens at the frame end
        unsigned fast = 0, slow = 0;
        int extra = -1, end_err = 0;
        if (mask[best] != 0) {
          const int idle = best & 1, align = (best >> 1) & 1, start = best >> 2;
          for (int p = 0; p < 9; p++) {
            if (!(mask[best] >> p & 1)) continue;
            uint32_t msg = PAY[p];
            if (start) msg = (msg << 1) | (uint32_t)(start - 1);
            if (run(cfg, idle, align, msg, 19, 20, false).pass) fast |= 1u << p;
            if (run(cfg, idle, align, msg, 21, 20, false).pass) slow |= 1u << p;
          }
          for (int p = 5; p < 9; p++) {
            if (!(mask[best] >> p & 1)) continue;
            uint32_t msg = PAY[p];
            if (start) msg = (msg << 1) | (uint32_t)(start - 1);
            Result r = run(cfg, idle, align, msg, DIV, DIV, true);
            extra = r.extra; end_err = r.end_err;
            break;
          }
        }

        printf("%d,%d,%04x", k, toggle, table);
        for (int c = 0; c < 12; c++) printf(",%x", mask[c]);
        printf(",%d,%x,%x,%d,%d\n", best, fast, slow, extra, end_err);
      }
    }
  }
  fprintf(stderr, "clocks simulated: %llu\n", (unsigned long long)clocks);
  delete d;
  return 0;
}
