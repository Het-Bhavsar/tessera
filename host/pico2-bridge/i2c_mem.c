// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
//
// The 256-byte I2C memory the Pico plays, good or with one rule broken on purpose, so that the chip's
// bug hunter has something to find. The faults are those of sdk/tessera/devices.py (BUGGY_PARTS);
// sdk/tests/test_bridge_e2e.py compares the two.

#include "i2c_mem.h"

#include "bridge.h"

enum { GOOD, SMALL_PAGE, STUCK_POINTER, FIFTH_WRITE, WEAK_BIT };

static uint8_t fault, ptr, reads, row;
static int first, stored;

void mem_reset(uint8_t f) {
    for (int i = 0; i < 256; i++) bridge_i2c_mem[i] = 0xFF;
    fault = f;
    ptr = reads = row = 0;
    first = 1;
    stored = 0;
}

void mem_end(void) {
    first = 1;
    stored = 0;
    reads = 0;
}

void mem_write(uint8_t b) {
    if (first) {
        ptr = b;
        first = 0;
        return;
    }
    if (!stored) row = (uint8_t)((row + 1) % 5);
    stored = 1;
    if (fault != FIFTH_WRITE || row) bridge_i2c_mem[ptr] = b;       // every fifth write in a row is lost
    if (fault == SMALL_PAGE) ptr = (uint8_t)((ptr & 0xF8) | ((ptr + 1) & 7));    // wraps inside 8 bytes
    else ptr++;
}

uint8_t mem_read(void) {
    uint8_t v = bridge_i2c_mem[ptr];
    row = 0;
    if (fault == WEAK_BIT && ptr == 9 && bridge_i2c_mem[8] & 0x40) v &= 0xBF;
    if (reads < 3) reads++;
    else reads = 4;
    if (fault != STUCK_POINTER || reads != 3) ptr++;                 // stays after a read's third byte
    return v;
}
