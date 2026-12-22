// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
//
// The Pico 2 as the other device on an I2C bus: the RP2350's own I2C block on GP16 (SDA) and
// GP17 (SCL), as a 256-byte memory (T) or as the controller (C). The memory runs on core 1, so its
// interrupts do not disturb the SPI frames on core 0. The bus needs pull-up resistors to 3.3 V.

#include "bridge.h"
#include "i2c_part.h"

#include "hardware/gpio.h"
#include "hardware/i2c.h"
#include "pico/i2c_slave.h"
#include "pico/multicore.h"

#define PIN_SDA 16
#define PIN_SCL 17
#define PORT i2c0

static uint8_t ptr;
static bool first;                          // the next byte written is the pointer

static void on_event(i2c_inst_t *i2c, i2c_slave_event_t ev) {
    if (ev == I2C_SLAVE_RECEIVE) {
        uint8_t b = i2c_read_byte_raw(i2c);
        if (first) ptr = b;
        else bridge_i2c_mem[ptr++] = b;
        first = false;
    } else if (ev == I2C_SLAVE_REQUEST) {   // SCL is held low until this byte is there
        i2c_write_byte_raw(i2c, bridge_i2c_mem[ptr++]);
    } else {
        first = true;                       // STOP or repeated START
    }
}

static void pins(gpio_function_t f) {
    gpio_set_function(PIN_SDA, f);
    gpio_set_function(PIN_SCL, f);
}

static void core1(void) {
    bool on = false;
    for (;;) {
        uint32_t addr = multicore_fifo_pop_blocking();
        if (on) {
            pins(GPIO_FUNC_SIO);            // inputs: both lines released
            i2c_slave_deinit(PORT);
            i2c_deinit(PORT);
        }
        on = addr != 0;
        if (on) {
            for (int i = 0; i < 256; i++) bridge_i2c_mem[i] = 0xFF;
            ptr = 0;
            first = true;
            i2c_init(PORT, 400000);         // also sets the block's spike filter
            i2c_slave_init(PORT, (uint8_t)addr, on_event);
            pins(GPIO_FUNC_I2C);
        }
        multicore_fifo_push_blocking(0);
    }
}

void i2c_part_init(void) {
    for (uint p = PIN_SDA; p <= PIN_SCL; p++) {
        gpio_init(p);                       // input
        gpio_disable_pulls(p);
    }
    multicore_launch_core1(core1);
}

void bridge_i2c_target(uint8_t addr) {
    multicore_fifo_push_blocking(addr);
    multicore_fifo_pop_blocking();
}

int bridge_i2c_transfer(uint32_t hz, uint8_t addr, const uint8_t *tx, size_t n, uint8_t *rx, size_t r) {
    bridge_i2c_target(0);
    i2c_init(PORT, hz);
    pins(GPIO_FUNC_I2C);
    uint limit = (uint)((n + r + 2) * 9 * 1000000ull / hz) * 4 + 10000;     // us
    int st = 0;
    if (n) st = i2c_write_timeout_us(PORT, addr, tx, n, r != 0, limit);
    if (st >= 0 && r) st = i2c_read_timeout_us(PORT, addr, rx, r, false, limit);
    pins(GPIO_FUNC_SIO);
    i2c_deinit(PORT);
    return st >= 0 ? BRIDGE_I2C_OK : st == PICO_ERROR_TIMEOUT ? BRIDGE_I2C_TIMEOUT : BRIDGE_I2C_NACK;
}
