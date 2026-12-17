// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
//
// Commands (one per line, hex numbers, replies end with a newline):
//   V                    -> tessera-bridge 1
//   W aa vvvvvvvv        -> K                      register write
//   R aa                 -> vvvvvvvv               register read
//   B aa n v1 .. vn      -> K                      n writes to one address (IMEM_DATA bursts)
//   P e n v1 .. vn       -> K                      push n words into engine e's TX FIFO, waiting
//                                                  for space (STATUS[14:12] < 2) on the bridge
//   D e n [t]            -> v1 .. vn               pop n words from engine e's RX FIFO, polling
//                                                  STATUS[17:15]; gives up after t polls
//                                                  (default 100000) -> E timeout v1 .. vk
// Errors: E <reason>. Register frame on SPI: byte 0 = {write, addr[6:0]}, bytes 1-4 = data,
// MSB first (docs/isa.md, host registers).

#include "bridge.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

uint32_t bridge_read(uint8_t addr) {
    uint8_t tx[5] = {(uint8_t)(addr & 0x7F), 0, 0, 0, 0}, rx[5] = {0};
    bridge_spi_frame(tx, rx, 5);
    return (uint32_t)rx[1] << 24 | (uint32_t)rx[2] << 16 | (uint32_t)rx[3] << 8 | rx[4];
}

void bridge_write(uint8_t addr, uint32_t v) {
    uint8_t tx[5] = {(uint8_t)(0x80 | (addr & 0x7F)), (uint8_t)(v >> 24), (uint8_t)(v >> 16),
                     (uint8_t)(v >> 8), (uint8_t)v};
    uint8_t rx[5];
    bridge_spi_frame(tx, rx, 5);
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
    case 'P':
        if (!parse(&p, &a) || !parse(&p, &b) || a > 3 || b > BRIDGE_MAX_WORDS) break;
        for (uint32_t i = 0; i < b; i++) {
            if (!parse(&p, &c)) return (size_t)snprintf(out, n, "E short push at %lu", (unsigned long)i);
            unsigned polls = 0;
            while (((bridge_read(eng_reg(a, 2)) >> 12) & 7) >= 2)
                if (++polls > 1000000) return (size_t)snprintf(out, n, "E tx full");
            bridge_write(eng_reg(a, 0), c);
        }
        return (size_t)snprintf(out, n, "K");
    case 'D': {
        if (!parse(&p, &a) || !parse(&p, &b) || a > 3 || b > BRIDGE_MAX_WORDS) break;
        uint32_t tries = 100000, vals[BRIDGE_MAX_WORDS];
        parse(&p, &tries);
        uint32_t got = 0;
        for (uint32_t t = 0; t < tries && got < b; t++) {
            unsigned cnt = (bridge_read(eng_reg(a, 2)) >> 15) & 7;
            while (cnt-- && got < b) vals[got++] = bridge_read(eng_reg(a, 1));
        }
        size_t len = got < b ? (size_t)snprintf(out, n, "E timeout") : 0;
        for (uint32_t i = 0; i < got && len + 10 < n; i++)
            len += (size_t)snprintf(out + len, n - len, len ? " %08lx" : "%08lx", (unsigned long)vals[i]);
        return len;
    }
    default:
        break;
    }
    return (size_t)snprintf(out, n, "E bad command");
}
