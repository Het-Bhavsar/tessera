# Logic-analyzer protocol check, 2026-12-21

Setup: Vaaman V0.3, 60 MHz build of commit 3cababf (placement seed 4: Efinity Fmax 65.660 MHz, setup +1.437 ns, hold +0.307 ns), Pico 2 with `tessera-bridge 3.1`, reset wire connected.

Run: Vaaman FPGA via /dev/cu.usbmodem2101, sigrok fx2lafw; analyzer 24 MS/s; captures in this folder.
Decoded with the SDK's independent decoders and device models (tessera.decode, tessera.devices) after putting each capture on the 60 MHz clock grid.

| Demo | Needs | Result | Detail |
|---|---|---|---|
| uart_3M | analyzer only | PASS | decoded b'Tessera on FPGA\x00\xffU\xaa'; 95 edges inside frames, worst 0.10 bit off the bit grid (analyzer resolution 0.12 bit) |
| uart_115200 | analyzer only | PASS | decoded b'Hello, Jane Street' (bit = 521 clocks) |
| spi_mode0 | analyzer only | PASS | MOSI decoded 9f00a53c (mode 0, 3.75 MHz SCK) |
| spi_mode1 | analyzer only | PASS | MOSI decoded 9f00a53c (mode 1, 3.75 MHz SCK) |
| spi_mode2 | analyzer only | PASS | MOSI decoded 9f00a53c (mode 2, 3.75 MHz SCK) |
| spi_mode3 | analyzer only | PASS | MOSI decoded 9f00a53c (mode 3, 3.75 MHz SCK) |
| ws2812 | optional: a WS2812 strip on uo[1] (5 V strips usually read 3.3 V data; keep the wire short) | PASS | LED model latched [[(255, 0, 0), (0, 255, 0), (0, 0, 255), (16, 32, 64)]], timing errors [] |
| dmx512 | optional: an RS-485 transceiver and a DMX fixture | PASS | receiver model: [(0, b'\xff\x00\x80@\x01')], errors [] |
| nec_ir | optional: an IR LED (with transistor) on uo[1] | PASS | IR receiver model: [(1, 254, True)], carrier 37.95-38.05 kHz, errors [] |
| usb_low_speed | logic level only: no USB transceiver; D+ on uo[5], D- on uo[4] at low speed | PASS | packets [('SETUP', True), ('DATA0', True)], EOP bits [0.0, 2.02] |
| new_line_coding | analyzer only | PASS | 128 chips expected, found at chip 0 of 128 |
| three_at_once | analyzer only | PASS | UART b'UART', SPI 5ac3, LEDs [(1, 2, 3), (4, 5, 6)] |
| live_reprogram | analyzer only | PASS | engine 1 SPI mode 0, UART, new line coding, SPI mode 3: [True, True, True, True], reloads 17.73/15.81/25.16/3.84 ms; meanwhile engine 0 sent 5647 UART bytes (in order True, spacing within 3 clocks), engine 2 2258 LED frames (in order True, spacing within 3 clocks) |

Notes:

- `i2c_400k` was not run: no pull-ups, and a CAN module drives `uio[1]`.
- In the first run of the day `live_reprogram` failed in its table-coding step. The captured pulses were right: the first chip is
  at the line's idle level, so it has no edge to find it by, and this check, unlike `new_line_coding`, did not allow for that. With that
  fixed in `capture/demos.py`, the failed capture decodes, flipping one pulse of it still fails, and 6 of 6 further
  runs on the board pass (this report is the last).
- Analyzer: one sample is 2.5 chip clocks, so "within 3 clocks" is the resolution of the measurement.
