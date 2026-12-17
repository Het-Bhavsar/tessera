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

uint32_t bridge_read(uint8_t addr);
void bridge_write(uint8_t addr, uint32_t value);

// Executes one command line (without the newline) and writes the reply (without newline)
// into out (out_len bytes). Returns the reply length.
size_t bridge_command(const char *line, char *out, size_t out_len);

#define BRIDGE_VERSION "tessera-bridge 1"
#define BRIDGE_MAX_WORDS 128

#endif
