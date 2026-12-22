// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
// The chip's Verilog, compiled by Verilator, with its SPI host port.
#pragma once
#include <cstdint>
#include <cstdio>
#include <cstdlib>

#include "Vtt_um_tessera_het.h"
#include "verilated.h"

struct Chip {
  VerilatedContext ctx;
  Vtt_um_tessera_het top{init(ctx)};
  static VerilatedContext* init(VerilatedContext& c) { c.randReset(2); c.randSeed(1); return &c; }  // random power-up
  uint64_t clocks = 0;
  void tick() {
    top.clk = 0; top.eval();
    top.clk = 1; top.eval();
    clocks++;
  }
  void run(int n) { while (n--) tick(); }
  void pin(int b, int v) { top.ui_in = (top.ui_in & ~(1 << b)) | (v << b); }
  void write(uint32_t addr, uint32_t data) {     // SPI mode 0, SCK = clk / 8, 40 bits, MSB first
    uint64_t f = (uint64_t)(0x80 | addr) << 32 | data;
    pin(1, 0); run(8);
    for (int i = 39; i >= 0; i--) {
      pin(2, (f >> i) & 1); run(4);
      pin(0, 1); run(4);
      pin(0, 0);
    }
    run(8); pin(1, 1); run(16);
  }
  // Reset, then the register writes of a file ("address data", hex); the host port stays idle after.
  int boot(const char* path) {
    top.ena = 1; top.rst_n = 0; top.ui_in = 2; top.uio_in = 0;
    run(10); top.rst_n = 1; run(10);
    FILE* f = fopen(path, "r");
    if (!f) { perror(path); exit(1); }
    unsigned a, d; int n = 0;
    while (fscanf(f, "%x %x", &a, &d) == 2) { write(a, d); n++; }
    fclose(f);
    return n;
  }
};
