// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
//
// The chip's Verilog hunts for bugs in an I2C memory that one of its own engines plays.
//   hunt WRITES.txt LIMIT < CHANGES     each line of CHANGES: "word value" (hex), one changed
//                                       instruction of engine 2; "100 0" = change nothing
// For each line: power up with random flip-flops, load WRITES, apply the change, let the chip run
// alone for up to LIMIT clocks. The two bus lines have pull-ups and nothing else is connected.
// Prints "word value CLOCKS 0" if no bug was found, or "word value CLOCKS 1 REPEATS report ...",
// where REPEATS = how often the trigger pin rose in the 3 million clocks after the report.
#include "../linux/chip.h"

struct Board {
  Chip c;
  void run(uint64_t n) {
    while (n--) {
      c.top.uio_in = (uint8_t)(c.top.uio_out | ~c.top.uio_oe);      // pull-ups
      c.tick();
    }
  }
  // One host frame (SPI mode 0, SCK = clk / 8). Returns status byte << 32 | data.
  uint64_t frame(int write, uint32_t addr, uint32_t data = 0) {
    uint64_t f = (uint64_t)(write << 7 | addr) << 32 | data, r = 0;
    c.pin(1, 0); run(12);
    for (int i = 39; i >= 0; i--) {
      c.pin(2, f >> i & 1); run(4);
      r = r << 1 | (c.top.uo_out & 1);
      c.pin(0, 1); run(4);
      c.pin(0, 0);
    }
    run(8); c.pin(1, 1); run(16);
    return r;
  }
};

enum { IMEM_ADDR = 0x08, IMEM_DATA = 0x09, EVENTS = 0x0A, LINK = 0x0D, CTRL = 0x07, RXFIFO0 = 0x11 };

int main(int argc, char** argv) {
  if (argc < 3) return 2;
  uint64_t limit = strtoull(argv[2], 0, 0);
  unsigned word, value;
  while (scanf("%x %x", &word, &value) == 2) {
    Board b;
    b.c.boot(argv[1]);                            // everything but the start
    if (word < 256) { b.frame(1, IMEM_ADDR, 2 << 8 | word); b.frame(1, IMEM_DATA, value); }
    b.frame(1, CTRL, 0x070707);
    uint64_t t0 = b.c.clocks;
    bool found = false;
    while (!found && b.c.clocks - t0 < limit) {
      b.run(50000);
      found = b.frame(0, EVENTS) & 1;
    }
    printf("%x %x %llu %d", word, value, (unsigned long long)(b.c.clocks - t0), found);
    if (found) {
      b.frame(1, LINK, 0);
      b.frame(1, EVENTS, 3);
      uint32_t rep[40];
      for (int n = 0, tries = 0; n < 40 && tries < 4000; tries++) {
        uint64_t r = b.frame(0, RXFIFO0);
        if (r >> 38 & 1) rep[n++] = (uint32_t)r;
      }
      b.frame(1, LINK, 2 | 1 << 2);
      b.frame(1, EVENTS, 1);
      int rises = 0, last = 1;
      for (int i = 0; i < 3000000; i++) {
        b.run(1);
        int t = b.c.top.uo_out >> 1 & 1;
        rises += t && !last;
        last = t;
      }
      printf(" %d", rises);
      for (uint32_t w : rep) printf(" %x", w);
    }
    printf("\n");
    fflush(stdout);
  }
}
