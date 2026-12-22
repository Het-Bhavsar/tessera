// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
//
// Commands (one per line, hex numbers, replies end with a newline):
//   V                    -> tessera-bridge 3.3
//   Q 0|1                -> K                      quad host link off/on (VERSION 5): writes
//                                                  HOSTCFG in the current mode, then switches
//   S hz                 -> actual hz (hex)              set the SPI clock (chip limit: clk/8)
//   W aa vvvvvvvv        -> K                      register write
//   R aa                 -> vvvvvvvv               register read
//   B aa n v1 .. vn      -> K                      n writes to one address (IMEM_DATA bursts)
//   P e n v1 .. vn       -> K                      push n words into engine e's TX FIFO: one
//                                                  frame per try; the frame's status byte says
//                                                  whether the FIFO had room (else retried)
//   D e n [t]            -> v1 .. vn               pop n words from engine e's RX FIFO: one frame
//                                                  per try, kept when its status byte says the
//                                                  FIFO had data; gives up after t frames
//                                                  (default 100000) -> E timeout v1 .. vk
//   T aa [f]             -> K                      play a 256-byte I2C memory at address aa (0 = off),
//                                                  f = 1-4: with one planted fault (i2c_mem.c)
//   M off n              -> bytes                  that memory, read here and not over I2C
//   C hz aa r [b1 .. bn] -> K bytes                I2C controller: write n bytes, then read r
// Errors: E <reason>. Register frame on SPI: byte 0 = {write, addr[6:0]}, bytes 1-4 = data,
// MSB first; MISO returns the status byte during byte 0 (docs/isa.md, host interface).

#include "bridge.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

uint8_t bridge_last_status;
volatile uint8_t bridge_i2c_mem[256];

uint32_t bridge_read(uint8_t addr) {
    uint8_t tx[5] = {(uint8_t)(addr & 0x7F), 0, 0, 0, 0}, rx[5] = {0};
    bridge_spi_frame(tx, rx, 5);
    bridge_last_status = rx[0];
    return (uint32_t)rx[1] << 24 | (uint32_t)rx[2] << 16 | (uint32_t)rx[3] << 8 | rx[4];
}

void bridge_write(uint8_t addr, uint32_t v) {
    uint8_t tx[5] = {(uint8_t)(0x80 | (addr & 0x7F)), (uint8_t)(v >> 24), (uint8_t)(v >> 16),
                     (uint8_t)(v >> 8), (uint8_t)v};
    uint8_t rx[5] = {0};
    bridge_spi_frame(tx, rx, 5);
    bridge_last_status = rx[0];
}

static uint8_t eng_reg(unsigned e, unsigned off) { return (uint8_t)(0x10 * (e + 1) + off); }

static int parse(const char **p, uint32_t *v) {
    char *end;
    while (**p == ' ') (*p)++;
    if (!**p) return 0;
    unsigned long x = strtoul(*p, &end, 16);
    if (end == *p) return 0;
    *v = (uint32_t)x;
    *p = end;
    return 1;
}

size_t bridge_command(const char *line, char *out, size_t n) {
    const char *p = line + 1;
    uint32_t a, b, c;
    switch (line[0]) {
    case 'V':
        return (size_t)snprintf(out, n, "%s", BRIDGE_VERSION);
    case 'W':
        if (!parse(&p, &a) || !parse(&p, &b)) break;
        bridge_write((uint8_t)a, b);
        return (size_t)snprintf(out, n, "K");
    case 'R':
        if (!parse(&p, &a)) break;
        return (size_t)snprintf(out, n, "%08lx", (unsigned long)bridge_read((uint8_t)a));
    case 'B':
        if (!parse(&p, &a) || !parse(&p, &b) || b > BRIDGE_MAX_WORDS) break;
        for (uint32_t i = 0; i < b; i++) {
            if (!parse(&p, &c)) return (size_t)snprintf(out, n, "E short burst at %lu", (unsigned long)i);
            bridge_write((uint8_t)a, c);
        }
        return (size_t)snprintf(out, n, "K");
    case 'Q':
        if (!parse(&p, &a) || a > 1) break;
        bridge_write(0x0C, a);                            // HOSTCFG, still in the old mode
        if (!bridge_set_quad((int)a)) {
            if (a) bridge_write(0x0C, 0);                 // no quad wiring here: stay on one lane
            return (size_t)snprintf(out, n, "E quad not supported");
        }
        return (size_t)snprintf(out, n, "K");
    case 'S':
        if (!parse(&p, &a)) break;
        return (size_t)snprintf(out, n, "%lx", (unsigned long)bridge_set_spi_hz(a));
    case 'P':
        if (!parse(&p, &a) || !parse(&p, &b) || a > 2 || b > BRIDGE_MAX_WORDS) break;
        for (uint32_t i = 0; i < b; i++) {
            if (!parse(&p, &c)) return (size_t)snprintf(out, n, "E short push at %lu", (unsigned long)i);
            unsigned tries = 0;
            for (;;) {
                bridge_write(eng_reg(a, 0), c);
                if ((bridge_last_status & 3) != 1) return (size_t)snprintf(out, n, "E no link (status %02x)", bridge_last_status);
                if ((bridge_last_status >> (7 - 2 * a)) & 1) break;          // it had room: accepted
                if (++tries > 1000000) return (size_t)snprintf(out, n, "E tx full");
            }
        }
        return (size_t)snprintf(out, n, "K");
    case 'D': {
        if (!parse(&p, &a) || !parse(&p, &b) || a > 2 || b > BRIDGE_MAX_WORDS) break;
        uint32_t tries = 100000, vals[BRIDGE_MAX_WORDS];
        parse(&p, &tries);
        uint32_t got = 0;
        for (uint32_t t = 0; t < tries && got < b; t++) {
            uint32_t v = bridge_read(eng_reg(a, 1));
            if ((bridge_last_status & 3) != 1) return (size_t)snprintf(out, n, "E no link (status %02x)", bridge_last_status);
            if ((bridge_last_status >> (6 - 2 * a)) & 1) vals[got++] = v;     // it had data
        }
        size_t len = got < b ? (size_t)snprintf(out, n, "E timeout") : 0;
        for (uint32_t i = 0; i < got && len + 10 < n; i++)
            len += (size_t)snprintf(out + len, n - len, len ? " %08lx" : "%08lx", (unsigned long)vals[i]);
        return len;
    }
    case 'T':
        if (!parse(&p, &a) || a > 0x77) break;
        if (!parse(&p, &b)) b = 0;
        if (b > BRIDGE_I2C_FAULTS) break;
        bridge_i2c_target((uint8_t)a, (uint8_t)b);
        return (size_t)snprintf(out, n, "K");
    case 'M': {
        if (!parse(&p, &a) || !parse(&p, &b) || !b || a > 255 || b > 256 - a) break;
        size_t len = 0;
        for (uint32_t i = 0; i < b; i++)
            len += (size_t)snprintf(out + len, n - len, "%02x", bridge_i2c_mem[a + i]);
        return len;
    }
    case 'C': {
        static uint8_t tx[BRIDGE_I2C_MAX], rx[BRIDGE_I2C_MAX];
        uint32_t r, k = 0;
        if (!parse(&p, &a) || !parse(&p, &b) || !parse(&p, &r) || b > 0x77 || r > BRIDGE_I2C_MAX) break;
        if (a < 10000 || a > 400000) break;
        while (k < BRIDGE_I2C_MAX && parse(&p, &c)) tx[k++] = (uint8_t)c;
        if (!k && !r) break;
        int st = bridge_i2c_transfer(a, (uint8_t)b, tx, k, rx, r);
        if (st) return (size_t)snprintf(out, n, "E i2c %s", st == BRIDGE_I2C_NACK ? "nack" : "timeout");
        size_t len = (size_t)snprintf(out, n, "K ");
        for (uint32_t i = 0; i < r; i++) len += (size_t)snprintf(out + len, n - len, "%02x", rx[i]);
        return len;
    }
    default:
        break;
    }
    return (size_t)snprintf(out, n, "E bad command");
}
