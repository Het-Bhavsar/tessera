// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
//
// Runs the bridge's command handler on a PC against a software model of Tessera's SPI
// register port (frame format from docs/isa.md): registers, IMEM auto-increment, one engine
// whose TX FIFO (2 deep) drains into its RX FIFO (2 deep) as value + 1.
// Build and run: cc -O2 -o test_bridge test_bridge.c bridge.c && ./test_bridge

#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "bridge.h"

static uint32_t regs[128], imem[256], txf[2], rxf[2];
static unsigned imem_addr, ntx, nrx, frames, stall, dropped;

static void engine_step(void) {          // the "engine": moves one word per frame when it can
    if (stall) { stall--; return; }
    if (ntx && nrx < 2) {
        rxf[nrx++] = txf[0] + 1;
        txf[0] = txf[1];
        ntx--;
    }
}

uint32_t bridge_set_spi_hz(uint32_t hz) { return hz; }
static int quad_ok = 1, quad_on;
int bridge_set_quad(int on) { if (!quad_ok) return 0; quad_on = on; return 1; }

static unsigned i2c_at, i2c_fault, i2c_hz;
void bridge_i2c_target(uint8_t addr, uint8_t fault) { i2c_at = addr; i2c_fault = fault; }
int bridge_i2c_transfer(uint32_t hz, uint8_t addr, const uint8_t *tx, size_t n, uint8_t *rx, size_t r) {
    i2c_hz = hz;                                 // a memory at 0x50 whose pointer starts at 0
    if (addr != 0x50) return addr == 0x51 ? BRIDGE_I2C_TIMEOUT : BRIDGE_I2C_NACK;
    uint8_t ptr = n ? tx[0] : 0;
    for (size_t i = 1; i < n; i++) bridge_i2c_mem[ptr++] = tx[i];
    for (size_t i = 0; i < r; i++) rx[i] = bridge_i2c_mem[ptr++];
    return BRIDGE_I2C_OK;
}

static uint8_t status_byte(void) {           // engine 0 only in this model
    return (uint8_t)((ntx < 2) << 7 | (nrx > 0) << 6 | 0x28 | 0x01);   // engines 1, 2 idle
}

static uint32_t reg_read(uint8_t a) {
    if (a == 0x00) return 0x54455331;
    if (a == 0x12) return ntx << 12 | nrx << 15;
    if (a == 0x11) {
        uint32_t v = nrx ? rxf[0] : 0;
        if (nrx) { rxf[0] = rxf[1]; nrx--; }
        return v;
    }
    return regs[a];
}

static void reg_write(uint8_t a, uint32_t v) {
    if (a == 0x08) imem_addr = v & 0xFF;
    else if (a == 0x09) imem[imem_addr++ & 0xFF] = v;
    else if (a == 0x10) { if (ntx < 2) txf[ntx++] = v; else dropped++; }   // full: dropped, as in RTL
    else regs[a] = v;
}

void bridge_spi_frame(const uint8_t *tx, uint8_t *rx, size_t n) {
    assert(n == 5);
    frames++;
    uint8_t a = tx[0] & 0x7F;
    uint32_t v = (uint32_t)tx[1] << 24 | (uint32_t)tx[2] << 16 | (uint32_t)tx[3] << 8 | tx[4];
    rx[0] = status_byte();                  // captured when CS_N falls, before this frame acts
    if (tx[0] & 0x80) {
        reg_write(a, v);
        memset(rx + 1, 0, 4);
    } else {
        uint32_t r = reg_read(a);
        rx[1] = r >> 24; rx[2] = r >> 16; rx[3] = r >> 8; rx[4] = r;
    }
    engine_step();
}

static const char *cmd(const char *line) {
    static char out[1600];
    bridge_command(line, out, sizeof out);
    return out;
}

int main(void) {
    assert(!strcmp(cmd("V"), BRIDGE_VERSION));
    assert(!strcmp(cmd("R 00"), "54455331"));
    assert(!strcmp(cmd("W 03 deadbeef"), "K"));
    assert(!strcmp(cmd("R 03"), "deadbeef"));
    assert(!strcmp(cmd("W 08 00000010"), "K"));
    assert(!strcmp(cmd("B 09 3 11111111 22222222 33333333"), "K"));
    assert(imem[0x10] == 0x11111111 && imem[0x12] == 0x33333333 && imem_addr == 0x13);
    assert(!strcmp(cmd("S 7270e0"), "7270e0"));
    stall = 20;                                   // engine busy: P must retry until there is room
    assert(!strcmp(cmd("P 0 3 a b c"), "K"));
    assert(dropped > 0 && "some tries hit a full FIFO and were retried");
    assert(!strcmp(cmd("D 0 2"), "0000000b 0000000c"));
    assert(!strcmp(cmd("D 0 1"), "0000000d"));
    assert(!strcmp(cmd("D 0 1 50"), "E timeout"));
    assert(!strcmp(cmd("B 09 2 1"), "E short burst at 1"));
    assert(!strcmp(cmd("Q 1"), "K") && quad_on && regs[0x0C] == 1);
    assert(!strcmp(cmd("R 03"), "deadbeef"));
    assert(!strcmp(cmd("Q 0"), "K") && !quad_on && regs[0x0C] == 0);
    quad_ok = 0;
    assert(!strcmp(cmd("Q 1"), "E quad not supported") && regs[0x0C] == 0);
    assert(!strcmp(cmd("Q 2"), "E bad command"));
    assert(!strcmp(cmd("X"), "E bad command"));
    assert(!strcmp(cmd("W 03"), "E bad command"));
    assert(!strcmp(cmd("T 50 4"), "K") && i2c_at == 0x50 && i2c_fault == 4);
    assert(!strcmp(cmd("T 50 5"), "E bad command") && i2c_fault == 4);
    assert(!strcmp(cmd("T 50"), "K") && i2c_at == 0x50 && i2c_fault == 0);
    assert(!strcmp(cmd("T 78"), "E bad command") && i2c_at == 0x50);
    assert(!strcmp(cmd("C 61a80 50 0 fe 1 2 a3"), "K ") && i2c_hz == 400000);
    assert(bridge_i2c_mem[0xFE] == 1 && bridge_i2c_mem[0xFF] == 2 && bridge_i2c_mem[0] == 0xA3);
    assert(!strcmp(cmd("C 186a0 50 2 fe"), "K 0102") && i2c_hz == 100000);
    assert(!strcmp(cmd("C 186a0 50 1"), "K a3"));
    assert(!strcmp(cmd("M fe 2"), "0102") && !strcmp(cmd("M 0 1"), "a3"));
    assert(strlen(cmd("M 0 100")) == 512 && strlen(cmd("C 186a0 50 100 0")) == 514);
    assert(!strcmp(cmd("M ff 2"), "E bad command") && !strcmp(cmd("M 0 ffffffff"), "E bad command"));
    assert(!strcmp(cmd("C 186a0 22 1"), "E i2c nack") && !strcmp(cmd("C 186a0 51 1"), "E i2c timeout"));
    assert(!strcmp(cmd("C 186a0 50 0"), "E bad command") && !strcmp(cmd("C 1 50 1"), "E bad command"));
    assert(!strcmp(cmd("C 186a0 50 101"), "E bad command") && !strcmp(cmd("T 0"), "K") && i2c_at == 0);
    printf("bridge command tests passed (%u SPI frames)\n", frames);
    return 0;
}
