// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
//
// Raspberry Pi Pico 2 (RP2350) firmware: USB serial line protocol -> Tessera host SPI.
// Wiring (3.3 V): GP18 -> ui[0] SCK, GP17 -> ui[1] CS_N, GP19 -> ui[2] MOSI,
// GP16 <- uo[0] MISO, GP20 -> rst_n (optional), GND. SPI mode 0 at 7.5 MHz: host SPI v2
// allows SCK up to clk/8 (7.5 MHz at 60 MHz); `S <hz>` lowers it for long wires.
// Optional: build with -DTESSERA_CLK_OUT=1 to output a 60 MHz chip clock on GP21 (GPOUT0,
// system clock set to 120 MHz and divided by 2).

#include <stdio.h>

#include "bridge.h"
#include "hardware/clocks.h"
#include "hardware/gpio.h"
#include "hardware/spi.h"
#include "pico/stdlib.h"

#define PIN_MISO 16
#define PIN_CS 17
#define PIN_SCK 18
#define PIN_MOSI 19
#define SPI_HZ 7500000

uint32_t bridge_set_spi_hz(uint32_t hz) {
    if (hz > SPI_HZ) hz = SPI_HZ;
    return spi_set_baudrate(spi0, hz);
}

void bridge_spi_frame(const uint8_t *tx, uint8_t *rx, size_t n) {
    gpio_put(PIN_CS, 0);
    sleep_us(1);                // >= 8 chip clocks before the first SCK edge
    spi_write_read_blocking(spi0, tx, rx, n);
    sleep_us(1);
    gpio_put(PIN_CS, 1);
    sleep_us(1);  // CS high for at least 16 chip clocks between frames
}

int main(void) {
#if TESSERA_CLK_OUT
    set_sys_clock_khz(120000, true);
    clock_gpio_init(21, CLOCKS_CLK_GPOUT0_CTRL_AUXSRC_VALUE_CLK_SYS, 2);
#endif
    stdio_init_all();
    spi_init(spi0, SPI_HZ);
    spi_set_format(spi0, 8, SPI_CPOL_0, SPI_CPHA_0, SPI_MSB_FIRST);
    gpio_set_function(PIN_MISO, GPIO_FUNC_SPI);
    gpio_set_function(PIN_SCK, GPIO_FUNC_SPI);
    gpio_set_function(PIN_MOSI, GPIO_FUNC_SPI);
    gpio_init(PIN_CS);
    gpio_set_dir(PIN_CS, GPIO_OUT);
    gpio_put(PIN_CS, 1);

    static char line[1600], reply[1600];
    size_t len = 0;
    for (;;) {
        int ch = getchar();
        if (ch == '\r') continue;
        if (ch == '\n') {
            line[len] = 0;
            if (len) {
                bridge_command(line, reply, sizeof reply);
                puts(reply);
            }
            len = 0;
        } else if (len + 1 < sizeof line) {
            line[len++] = (char)ch;
        }
    }
}
