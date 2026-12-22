// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
//
// Raspberry Pi Pico 2 (RP2350) firmware: USB serial line protocol -> Tessera host link.
// The link runs on a PIO state machine (tessera_spi.pio), on one lane or, after `Q 1`, on the
// quad host link (Tessera VERSION 5). Wiring (3.3 V, since bridge 3):
//   GP2  -> ui[2] MOSI (lane 0)        GP6 <- uo[0] MISO (lane 0)
//   GP3  -> ui[5] MOSI lane 1          GP7 <- uo[5] MISO lane 1      quad link only:
//   GP4  -> ui[6] MOSI lane 2          GP8 <- uo[6] MISO lane 2      leave unwired for
//   GP5  -> ui[7] MOSI lane 3          GP9 <- uo[7] MISO lane 3      one-lane use
//   GP10 -> ui[0] SCK                  GP11 -> ui[1] CS_N
//   GP20 -> rst_n (optional; driven high since 21 Dec 2026), GND.
//   GP16 SDA, GP17 SCL: optional, the Pico as another I2C device (i2c_part.c; released until T or C).
// GP3-5 stay inputs (high impedance) until `Q 1`, so ui[7:5] remain free for protocols.
// SCK up to clk/8 (7.5 MHz at 60 MHz) in both modes; `S <hz>` lowers it for long wires.
// Optional: build with -DTESSERA_CLK_OUT=1 to output a 60 MHz chip clock on GP21 (GPOUT0,
// system clock set to 120 MHz and divided by 2).
// Evidence: the command handler (bridge.c) is tested natively in CI; the one-lane link ran
// against the Vaaman FPGA on 21 Dec 2026. GP20 too (reset wire connected); the quad
// link has not run on hardware.

#include <stdio.h>

#include "bridge.h"
#include "hardware/clocks.h"
#include "hardware/gpio.h"
#include "hardware/pio.h"
#include "i2c_part.h"
#include "pico/stdlib.h"
#include "tessera_spi.pio.h"

#define PIN_MOSI0 2
#define PIN_MISO0 6
#define PIN_SCK 10
#define PIN_CS 11
#define PIN_RST_N 20
#define SCK_MAX_HZ 7500000

static PIO pio = pio0;
static uint sm, off1, off4;
static uint32_t sck_hz = SCK_MAX_HZ;
static int quad;

static void link_config(void) {
    pio_sm_set_enabled(pio, sm, false);
    pio_sm_config c = quad ? tessera_spi4_program_get_default_config(off4)
                           : tessera_spi1_program_get_default_config(off1);
    uint lanes = quad ? 4 : 1;
    sm_config_set_out_pins(&c, PIN_MOSI0, lanes);
    sm_config_set_in_pins(&c, PIN_MISO0);
    sm_config_set_sideset_pins(&c, PIN_SCK);
    sm_config_set_out_shift(&c, false, true, 8);      // MSB first, autopull every byte
    sm_config_set_in_shift(&c, false, true, 8);       // autopush every byte
    sm_config_set_clkdiv(&c, (float)clock_get_hz(clk_sys) / (8.0f * (float)sck_hz));
    pio_sm_set_consecutive_pindirs(pio, sm, PIN_MOSI0, 4, false);
    pio_sm_set_consecutive_pindirs(pio, sm, PIN_MOSI0, lanes, true);
    pio_sm_set_consecutive_pindirs(pio, sm, PIN_MISO0, 4, false);
    pio_sm_set_consecutive_pindirs(pio, sm, PIN_SCK, 1, true);
    pio_sm_set_pins_with_mask(pio, sm, 0, (1u << PIN_SCK) | (0xFu << PIN_MOSI0));
    pio_sm_init(pio, sm, quad ? off4 : off1, &c);
    pio_sm_set_enabled(pio, sm, true);
}

uint32_t bridge_set_spi_hz(uint32_t hz) {
    if (hz == 0) return 0;
    sck_hz = hz > SCK_MAX_HZ ? SCK_MAX_HZ : hz;
    link_config();
    return sck_hz;
}

int bridge_set_quad(int on) {
    quad = on;
    link_config();
    return 1;
}

void bridge_spi_frame(const uint8_t *tx, uint8_t *rx, size_t n) {
    gpio_put(PIN_CS, 0);
    sleep_us(1);                            // >= 8 chip clocks before the first SCK edge
    size_t r = 0;
    for (size_t i = 0; i < n; i++) {
        // At most 4 bytes in flight: that is the depth of the PIO's RX FIFO. With a 5th, a USB
        // interrupt here let the FIFO fill, the PIO stalled on the frame's last bit and sampled it
        // after the chip had moved on: bit 0 read as 0 (seen on the Vaaman, 21 Dec 2026).
        while (i - r >= 4) rx[r++] = (uint8_t)pio_sm_get_blocking(pio, sm);
        pio_sm_put_blocking(pio, sm, (uint32_t)tx[i] << 24);
    }
    while (r < n) rx[r++] = (uint8_t)pio_sm_get_blocking(pio, sm);
    sleep_us(1);                            // last SCK high phase ends, SCK idles low
    gpio_put(PIN_CS, 1);
    sleep_us(1);                            // CS high for at least 16 chip clocks between frames
}

int main(void) {
#if TESSERA_CLK_OUT
    set_sys_clock_khz(120000, true);
    clock_gpio_init(21, CLOCKS_CLK_GPOUT0_CTRL_AUXSRC_VALUE_CLK_SYS, 2);
#endif
    stdio_init_all();
    // Hold rst_n high. Undriven, the RP2350's pull-down fights the FPGA's weak pull-up and the
    // chip reset on every frame (seen on the Vaaman, 21 Dec 2026).
    gpio_init(PIN_RST_N);
    gpio_put(PIN_RST_N, 1);
    gpio_set_dir(PIN_RST_N, GPIO_OUT);
    gpio_init(PIN_CS);
    gpio_set_dir(PIN_CS, GPIO_OUT);
    gpio_put(PIN_CS, 1);
    for (uint p = PIN_MOSI0; p < PIN_MOSI0 + 4; p++) pio_gpio_init(pio, p);
    for (uint p = PIN_MISO0; p < PIN_MISO0 + 4; p++) pio_gpio_init(pio, p);
    pio_gpio_init(pio, PIN_SCK);
    sm = (uint)pio_claim_unused_sm(pio, true);
    off1 = pio_add_program(pio, &tessera_spi1_program);
    off4 = pio_add_program(pio, &tessera_spi4_program);
    link_config();
    i2c_part_init();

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
