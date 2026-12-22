// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
// The chip's Verilog as a shared library (Verilator), for rtl.py. The board is part of it: every pin the
// chip does not drive takes the outside level, or 1 (pull-up).
#include <cstdint>

#include "Vtt_um_tessera_het.h"
#include "verilated.h"

struct Rtl {
  VerilatedContext ctx;
  Vtt_um_tessera_het top{init(ctx)};
  static VerilatedContext* init(VerilatedContext& c) { c.randReset(2); c.randSeed(1); return &c; }
  uint64_t now = 0;
  uint32_t outside = 0xFFFFFF;                   // levels from outside; on uio a 0 always wins
  uint32_t level = 0;
  void settle() {
    uint32_t oe = top.uio_oe, o = top.uio_out;
    uint32_t uio = (o | ~oe) & (outside >> 16) & 0xFF;
    top.uio_in = uio;
    top.ui_in = outside & 0xFF;
    level = uio << 16 | (uint32_t)top.uo_out << 8 | (outside & 0xFF);
  }
  void tick() { top.clk = 0; top.eval(); top.clk = 1; top.eval(); now++; settle(); }
};

extern "C" {
Rtl* rtl_new() {
  Rtl* r = new Rtl;
  r->top.ena = 1; r->top.rst_n = 0;
  r->settle();
  for (int i = 0; i < 10; i++) r->tick();
  r->top.rst_n = 1;
  for (int i = 0; i < 10; i++) r->tick();
  return r;
}
void rtl_free(Rtl* r) { delete r; }
uint32_t rtl_level(Rtl* r) { return r->level; }
void rtl_outside(Rtl* r, uint32_t v) { r->outside = v; r->settle(); }
// Up to n clocks; stops after one in which a pin of `watch` changed. Returns the clocks run.
uint64_t rtl_run(Rtl* r, uint64_t n, uint32_t watch) {
  uint32_t start = r->level & watch;
  for (uint64_t i = 1; i <= n; i++) {
    r->tick();
    if ((r->level & watch) != start) return i;
  }
  return n;
}
}
