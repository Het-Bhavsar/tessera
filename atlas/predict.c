// Copyright (c) 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
//
// Line Code Atlas, prediction part. For every coding, set-up and message that atlas.cpp
// runs through the RTL, this works out from four rules in words (below, as in docs/isa.md)
// whether the message should come back. It shares no code with the Verilog: it builds the
// whole waveform and then judges it, where the RTL works chip by chip with counters.
// It is a second implementation by the same authors, not an outside specification.
// classify.py compares the two; a difference is a bug in one of them.
//
// Rules used:
//  1. Coder: bit i with previous bit p sends the K chips of table entry {p, bit}; in toggle
//     mode a 1 chip flips the line, otherwise the chip is the line level. Before the first
//     bit the previous bit is 0 and the line is at the idle level.
//  2. Receiver start: the first edge on the line must be the start of chip `align` of the
//     first symbol (chip 0 when K = 1).
//  3. Decoding: at each bit the two entries {p,0} and {p,1} must differ, or the receiver
//     cannot tell which was sent.
//  4. End of frame: more than 16 chips in a row with no edge ends the frame early.

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

static const uint32_t PAY[9] = {
    0x00000000u, 0xFFFFFFFFu, 0xAAAAAAAAu, 0x55555555u, 0xCCCCCCCCu,
    0x9E3779B9u, 0x7F4A7C15u, 0xF39CC060u, 0x5CEDC834u};

static int predict(uint32_t table, int k, int toggle, int idle, int align, uint32_t msg) {
  int w[128], n = 0, level = idle, prev = 0;
  const uint32_t kmask = (1u << k) - 1;
  for (int i = 0; i < 32; i++) {
    const int b = msg >> i & 1;
    const uint32_t e0 = (table >> (4 * (prev << 1 | 0))) & kmask;
    const uint32_t e1 = (table >> (4 * (prev << 1 | 1))) & kmask;
    if (e0 == e1) return 0;                               // rule 3
    const uint32_t e = b ? e1 : e0;
    for (int c = 0; c < k; c++) {
      const int chip = e >> c & 1;
      level = toggle ? level ^ chip : chip;
      w[n++] = level;
    }
    prev = b;
  }
  int first = -1;
  for (int j = 0; j < n; j++) {
    if (w[j] != (j ? w[j - 1] : idle)) { first = j; break; }
  }
  if (first != (k > 1 ? align : 0)) return 0;             // rule 2 (no edge at all: -1)
  int runlen = 1;
  for (int j = first + 1; j < n; j++) {
    if (w[j] == w[j - 1]) { if (++runlen > 16) return 0; }  // rule 4
    else runlen = 1;
  }
  return 1;
}

int main(int argc, char **argv) {
  int k_lo = 1, k_hi = 4;
  if (argc >= 3) { k_lo = atoi(argv[1]); k_hi = atoi(argv[2]); }
  for (int k = k_lo; k <= k_hi; k++) {
    const uint32_t kmask = (1u << k) - 1, ntab = 1u << (4 * k);
    for (int toggle = 0; toggle < 2; toggle++) {
      for (uint32_t idx = 0; idx < ntab; idx++) {
        uint32_t table = 0;
        for (int e = 0; e < 4; e++) table |= ((idx >> (k * e)) & kmask) << (4 * e);
        printf("%d,%d,%04x", k, toggle, table);
        for (int c = 0; c < 12; c++) {
          const int idle = c & 1, align = (c >> 1) & 1, start = c >> 2;
          unsigned m = 0;
          for (int p = 0; p < 9; p++) {
            uint32_t msg = PAY[p];
            if (start) msg = (msg << 1) | (uint32_t)(start - 1);
            if (predict(table, k, toggle, idle, align, msg)) m |= 1u << p;
          }
          printf(",%x", m);
        }
        printf("\n");
      }
    }
  }
  return 0;
}
