// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
#ifndef TESSERA_I2C_MEM_H
#define TESSERA_I2C_MEM_H

#include <stdint.h>

void mem_reset(uint8_t fault);   // all bytes 0xFF; fault as in i2c_mem.c
void mem_write(uint8_t b);       // one byte from the bus; the first of a transfer is the pointer
uint8_t mem_read(void);          // one byte to the bus
void mem_end(void);              // STOP or repeated START

#endif
