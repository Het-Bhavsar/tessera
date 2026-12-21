# Logic-analyzer protocol check, 2026-12-21

Run: Vaaman FPGA via the Pico 2 bridge, sigrok fx2lafw; analyzer 24 MS/s; captures in this folder.
Decoded with the SDK's independent decoders and device models (tessera.decode, tessera.devices) after putting each capture on the 48 MHz clock grid.

| Demo | Needs | Result | Detail |
|---|---|---|---|
| uart_3M | analyzer only | PASS | decoded b'Tessera on FPGA\x00\xffU\xaa'; 95 edges inside frames, worst 0.06 bit off the bit grid (analyzer resolution 0.12 bit) |
| uart_115200 | analyzer only | PASS | decoded b'Hello, Jane Street' (bit = 417 clocks) |
| spi_mode0 | analyzer only | PASS | MOSI decoded 9f00a53c (mode 0, 4 MHz SCK) |
| spi_mode1 | analyzer only | PASS | MOSI decoded 9f00a53c (mode 1, 4 MHz SCK) |
| spi_mode2 | analyzer only | PASS | MOSI decoded 9f00a53c (mode 2, 4 MHz SCK) |
| spi_mode3 | analyzer only | PASS | MOSI decoded 9f00a53c (mode 3, 4 MHz SCK) |
| i2c_400k | 4.7 kOhm pull-ups to 3.3 V on uio[0] SDA and uio[1] SCL; a target at --i2c-addr (e.g. a 24C02 EEPROM at 0x50) to see ACKs | SKIP | skipped: no analyzer channel for ['sda', 'scl'] in wiring.json |
| ws2812 | optional: a WS2812 strip on uo[1] (5 V strips usually read 3.3 V data; keep the wire short) | PASS | LED model latched [[(255, 0, 0), (0, 255, 0), (0, 0, 255), (16, 32, 64)]], timing errors [] |
| dmx512 | optional: an RS-485 transceiver and a DMX fixture | PASS | receiver model: [(0, b'\xff\x00\x80@\x01')], errors [] |
| nec_ir | optional: an IR LED (with transistor) on uo[1] | PASS | IR receiver model: [(1, 254, True)], carrier 37.88-38.00 kHz, errors [] |
| usb_low_speed | logic level only: no USB transceiver; D+ on uo[5], D- on uo[4] at low speed | PASS | packets [('SETUP', True), ('DATA0', True)], EOP bits [2.0, 2.03] |
| new_line_coding | analyzer only | PASS | 128 chips expected, found at chip 0 of 128 |
| three_at_once | analyzer only | PASS | UART b'UART', SPI 5ac3, LEDs [(1, 2, 3), (4, 5, 6)] |
| live_reprogram | analyzer only | PASS | engine 1 SPI mode 0, UART, new line coding, SPI mode 3: [True, True, True, True], reloads 11.14/5.54/4.56/5.48 ms; meanwhile engine 0 sent 5647 UART bytes (in order True, spacing within 3 clocks), engine 2 2258 LED frames (in order True, spacing within 3 clocks) |

Notes:

- 48 MHz build of main c773eff (`src/` has changed by one comment since), Pico 2 with `tessera-bridge 3.1`,
  reset wire connected. 13 demos pass; `i2c_400k` was skipped (not wired).
- `live_reprogram` also passed 6 of 6 runs with the same script on the previous bridge firmware. Its first
  run failed: at 6 clocks per chip the analyzer took 3 samples per chip, too few to count chips; the raw edge times
  of that capture decode correctly. The demo now uses 12 clocks per chip.
- Analyzer: one sample is 2 chip clocks, so "within 3 clocks" is the resolution of the measurement.
