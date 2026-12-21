# Logic-analyzer protocol check, 2026-12-21

Run: Vaaman FPGA via the Pico 2 bridge, sigrok fx2lafw; analyzer 24 MS/s; captures in this folder.
Decoded with the SDK's independent decoders and device models (tessera.decode, tessera.devices) after putting each capture on the 48 MHz clock grid.

| Demo | Needs | Result | Detail |
|---|---|---|---|
| uart_3M | analyzer only | PASS | decoded b'Tessera on FPGA\x00\xffU\xaa'; 95 edges inside frames, worst 0.19 bit off the bit grid (analyzer resolution 0.12 bit) |
| uart_115200 | analyzer only | PASS | decoded b'Hello, Jane Street' (bit = 417 clocks) |
| spi_mode0 | analyzer only | PASS | MOSI decoded 9f00a53c (mode 0, 4 MHz SCK) |
| spi_mode1 | analyzer only | PASS | MOSI decoded 9f00a53c (mode 1, 4 MHz SCK) |
| spi_mode2 | analyzer only | PASS | MOSI decoded 9f00a53c (mode 2, 4 MHz SCK) |
| spi_mode3 | analyzer only | PASS | MOSI decoded 9f00a53c (mode 3, 4 MHz SCK) |
| i2c_400k | 4.7 kOhm pull-ups to 3.3 V on uio[0] SDA and uio[1] SCL; a target at --i2c-addr (e.g. a 24C02 EEPROM at 0x50) to see ACKs | SKIP | skipped: no analyzer channel for ['sda', 'scl'] in wiring.json |
| ws2812 | optional: a WS2812 strip on uo[1] (5 V strips usually read 3.3 V data; keep the wire short) | PASS | LED model latched [[(255, 0, 0), (0, 255, 0), (0, 0, 255), (16, 32, 64)]], timing errors [] |
| dmx512 | optional: an RS-485 transceiver and a DMX fixture | PASS | receiver model: [(0, b'\xff\x00\x80@\x01')], errors [] |
| nec_ir | optional: an IR LED (with transistor) on uo[1] | PASS | IR receiver model: [(1, 254, True)], carrier 37.88-38.00 kHz, errors [] |
| usb_low_speed | logic level only: no USB transceiver; D+ on uo[5], D- on uo[4] at low speed | PASS | packets [('SETUP', True), ('DATA0', True)], EOP bits [2.0, 1.97] |
| new_line_coding | analyzer only | PASS | 128 chips expected, found at chip 0 of 128 |
| three_at_once | analyzer only | PASS | UART b'UART', SPI 5ac3, LEDs [(1, 2, 3), (4, 5, 6)] |

Notes:

- 48 MHz build of main c773eff; 8-channel 24 MS/s fx2lafw analyzer; channels as in `wiring.json`, each
  confirmed by driving one pin at a time. 12 demos pass; `i2c_400k` was skipped (no pull-ups fitted).
- The same 12 demos passed in 5 more runs in a row with the PC under load (60/60), with the final
  script. Earlier runs failed on capture-kit and SDK faults, listed in `docs/verification.md`.
- sigrok's own decoders read the same text from `uart_115200.vcd` and the same bytes from
  `spi_mode0.vcd` and `spi_mode3.vcd`.
- USB: the decoder's EOP length is not part of the check, and on some captures it reads 0.0.
