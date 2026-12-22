// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
//
// Tessera host bridge: a line protocol over USB serial, turned into Tessera's SPI register
// accesses. The command handler is plain C so it also builds and runs on a PC against a
// software model of the chip's SPI port (test_bridge.c).

#ifndef TESSERA_BRIDGE_H
#define TESSERA_BRIDGE_H

#include <stddef.h>
#include <stdint.h>

// Provided by the platform: one SPI frame with CS held low for all n bytes (mode 0, MSB first).
void bridge_spi_frame(const uint8_t *tx, uint8_t *rx, size_t n);

// Host SPI v2: every frame also returns the chip's status byte (captured when CS_N fell):
// engine e has TX space if bit 7-2e is set, RX data if bit 6-2e is set; bits 1:0 = 0b01.
extern uint8_t bridge_last_status;
uint32_t bridge_read(uint8_t addr);
void bridge_write(uint8_t addr, uint32_t value);

// Platform hook for the Q command: switch bridge_spi_frame between one lane and the quad host
// link (VERSION 5). Called after HOSTCFG was written in the old mode. Returns 0 if unsupported.
int bridge_set_quad(int on);

// Platform hook for the S command (SPI clock); returns the rate actually set, 0 if unsupported.
uint32_t bridge_set_spi_hz(uint32_t hz);

// Executes one command line (without the newline) and writes the reply (without newline)
// into out (out_len bytes). Returns the reply length.
size_t bridge_command(const char *line, char *out, size_t out_len);

// Platform hooks for the T and C commands: the Pico's own I2C block, as the far end of a test.
// Target: play a 256-byte memory (bridge_i2c_mem, first byte written = pointer) at a 7-bit address,
// 0 = off, good (fault 0) or with one planted fault (1-4, i2c_mem.c). Transfer (as controller): write n bytes, then read r (repeated START between them).
#define BRIDGE_I2C_MAX 256
extern volatile uint8_t bridge_i2c_mem[256];
#define BRIDGE_I2C_FAULTS 4
void bridge_i2c_target(uint8_t addr, uint8_t fault);
enum { BRIDGE_I2C_OK, BRIDGE_I2C_NACK, BRIDGE_I2C_TIMEOUT };
int bridge_i2c_transfer(uint32_t hz, uint8_t addr, const uint8_t *tx, size_t n, uint8_t *rx, size_t r);

#define BRIDGE_VERSION "tessera-bridge 3.3"
#define BRIDGE_MAX_WORDS 128

#endif
