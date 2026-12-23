// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
// Everything about the made-up device of unknown_wire.py except the pins: its line code, its frames, its
// registers and its bug. Plain C++, so CI runs this same file against the chip's Verilog (--verilog).
#pragma once
#include <stddef.h>
#include <stdint.h>
#include <string.h>

namespace wire {

const uint8_t SYNC = 0x4D;      // first byte of every frame, bit 0 first
const int K = 4;                // chips per bit
const int CHIP_US = 5;          // time of one chip
const int QUIET = 7;            // so many quiet chips end a frame

// What the wire does for a bit: [bit before][this bit]. We know of no standard that uses this code.
constexpr char CODE[2][2][K + 1] = {{"1000", "1100"}, {"1110", "1010"}};

static_assert(CODE[0][SYNC & 1][0] == '1', "encode() and the RMT unit begin a frame with its first edge");

const size_t MAX_BYTES = 5;                        // sync byte included
const size_t MAX_RUNS = MAX_BYTES * 8 * K + 1;

// A frame as run lengths in chips, high first, high and low in turn. Returns the number of runs, always even: the
// last one is low.
inline size_t encode(const uint8_t *data, size_t n, uint8_t *runs) {
  size_t r = 0;
  int level = 0, before = 0;
  for (size_t i = 0; i < 8 * n; i++) {
    int bit = data[i / 8] >> (i % 8) & 1;
    for (const char *c = CODE[before][bit]; *c; c++) {
      if (*c - '0' != level) {
        level ^= 1;
        runs[r++] = 0;
      }
      runs[r - 1]++;
    }
    before = bit;
  }
  if (level) runs[r++] = 1;
  return r;
}

// The bytes in a frame that was heard. A run of 0 means quiet until the end. Stops at the first pattern that
// the code does not have.
inline size_t decode(const uint8_t *runs, size_t n, uint8_t *data, size_t max) {
  size_t run = 0, bits = 0;
  int left = n ? runs[0] : 0, before = 0;
  memset(data, 0, max);
  while (bits < 8 * max) {
    char seen[K + 1] = {0};
    for (int c = 0; c < K; c++) {
      while (run < n && left == 0 && runs[run]) left = ++run < n ? runs[run] : 0;
      bool quiet = run >= n || runs[run] == 0;
      seen[c] = !quiet && run % 2 == 0 ? '1' : '0';
      if (!quiet) left--;
    }
    int bit = !strcmp(seen, CODE[before][1]) ? 1 : !strcmp(seen, CODE[before][0]) ? 0 : -1;
    if (bit < 0) break;
    data[bits / 8] |= bit << (bits % 8);
    before = bit;
    bits++;
  }
  return bits / 8;
}

// 16 registers. 'W' a d -> 'K'   'R' a -> d   'S' -> number of writes, register 0   anything else -> 'E'
struct Device {
  uint8_t reg[16], writes, just;
  int firmware;

  void reset(int fw) {
    memset(reg, 0, sizeof reg);
    writes = 0;
    just = 0xFF;
    firmware = fw;
  }

  size_t answer(const uint8_t *cmd, size_t n, uint8_t *out) {
    uint8_t written = just;
    just = 0xFF;
    if (n == 3 && cmd[0] == 'W') {
      just = cmd[1] & 15;
      reg[just] = cmd[2];
      writes++;
      out[0] = 'K';
      return 1;
    }
    if (n == 2 && cmd[0] == 'R') {
      uint8_t a = cmd[1] & 15;
      // The bug: straight after a write to register 4, register 5 reads as register 4
      if (firmware == 2 && written == 4 && a == 5) a = 4;
      out[0] = reg[a];
      return 1;
    }
    if (n == 1 && cmd[0] == 'S') {
      out[0] = writes;
      out[1] = reg[0];
      return 2;
    }
    out[0] = 'E';
    return 1;
  }

  // From one frame to the next. Returns the number of runs to send; 0: that was not for us.
  size_t frame(const uint8_t *runs, size_t n, uint8_t *reply) {
    uint8_t in[MAX_BYTES], out[MAX_BYTES];
    size_t got = decode(runs, n, in, MAX_BYTES);
    if (got < 2 || in[0] != SYNC) return 0;
    out[0] = SYNC;
    return encode(out, 1 + answer(in + 1, got - 1, out + 1), reply);
  }
};

// What the controller of a working system says, over and over.
const uint8_t TRAFFIC[][4] = {
    {3, 'W', 1, 0x9C}, {2, 'R', 1}, {1, 'S'}, {3, 'W', 4, 0x35}, {2, 'R', 7}, {3, 'W', 7, 0xE1}, {1, 'V'},
    {2, 'R', 4},       {3, 'W', 0, 0x5A}, {2, 'R', 0}, {3, 'W', 5, 0xFF}, {1, 'S'}, {2, 'R', 5}, {3, 'W', 2, 0x80},
    {1, 'V'},          {2, 'R', 2}, {3, 'W', 6, 0x07}, {2, 'R', 3}, {3, 'W', 3, 0xC2}, {2, 'R', 6}};
const size_t N_TRAFFIC = sizeof TRAFFIC / sizeof TRAFFIC[0];

inline size_t traffic(size_t k, uint8_t *runs) {
  const uint8_t *t = TRAFFIC[k % N_TRAFFIC];
  uint8_t f[4] = {SYNC};
  memcpy(f + 1, t + 1, t[0]);
  return encode(f, 1 + t[0], runs);
}

}  // namespace wire
