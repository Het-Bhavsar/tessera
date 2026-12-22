// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
//
// The bridge's command handler (bridge.c, unchanged) on a PC, with its SPI frames handed to
// another program over stdin/stdout, so the Python SDK can drive the Python chip model
// through the same firmware code (sdk/tests/test_bridge_e2e.py).
//   stdin : command lines, and SPI replies "S <rx bytes hex>"
//   stdout: "F <tx bytes hex>" for each SPI frame, "= <reply>" for each command
// Build: cc -O2 -o model_link model_link.c bridge.c

#include <stdio.h>
#include <string.h>

#include "bridge.h"

uint32_t bridge_set_spi_hz(uint32_t hz) { return hz; }
int bridge_set_quad(int on) { (void)on; return 1; }   // frames are logical bytes here
void bridge_i2c_target(uint8_t addr, uint8_t fault) { (void)addr; (void)fault; }
int bridge_i2c_transfer(uint32_t hz, uint8_t addr, const uint8_t *tx, size_t n, uint8_t *rx, size_t r) {
    (void)hz; (void)addr; (void)tx; (void)n; (void)rx; (void)r;
    return BRIDGE_I2C_NACK;                                    // nobody on this bus
}

void bridge_spi_frame(const uint8_t *tx, uint8_t *rx, size_t n) {
    printf("F ");
    for (size_t i = 0; i < n; i++) printf("%02x", tx[i]);
    printf("\n");
    fflush(stdout);
    char line[64];
    if (!fgets(line, sizeof line, stdin) || line[0] != 'S') {
        memset(rx, 0, n);
        return;
    }
    for (size_t i = 0; i < n; i++) {
        unsigned b = 0;
        sscanf(line + 2 + 2 * i, "%2x", &b);
        rx[i] = (uint8_t)b;
    }
}

int main(void) {
    static char line[1600], reply[1600];
    while (fgets(line, sizeof line, stdin)) {
        line[strcspn(line, "\r\n")] = 0;
        if (!line[0]) continue;
        bridge_command(line, reply, sizeof reply);
        printf("= %s\n", reply);
        fflush(stdout);
    }
    return 0;
}
