# The last six of the 21 Dec demos, on the ISA v1 build

Vaaman V0.3 at 60 MHz, build `tessera_vaaman_60mhz_isa1_efdfd15_seed0.hex` (ISA v1); Windows bench PC, Pico 2 with `tessera-bridge 3.3`. Saleae Logic, 24 MS/s, `run.py --no-trigger --la-settle 0.12 --slack 0.03`.
With the seven of [31 Dec](../2026-12-31-60mhz-rerun/capture_report.md), all thirteen demos of 21 Dec now pass on this build.
Repeated attempts are captures the analyzer did not deliver; a wrong decode is never retried.

Run: Vaaman FPGA via COM7, sigrok fx2lafw; analyzer 24 MS/s; captures in `C:\Users\sevak\reg31\cap_spi`.
Decoded with the SDK's independent decoders and device models (tessera.decode, tessera.devices) after putting each capture on the 60 MHz clock grid.

| Demo | Needs | Result | Detail |
|---|---|---|---|
| spi_mode0 | analyzer only | PASS | MOSI decoded 9f00a53c (mode 0, 3.75 MHz SCK) |
| spi_mode1 | analyzer only | PASS | MOSI decoded 9f00a53c (mode 1, 3.75 MHz SCK) [2 capture attempts] |
| spi_mode2 | analyzer only | PASS | MOSI decoded 9f00a53c (mode 2, 3.75 MHz SCK) [3 capture attempts] |
| spi_mode3 | analyzer only | PASS | MOSI decoded 9f00a53c (mode 3, 3.75 MHz SCK) |
| three_at_once | analyzer only | PASS | UART b'UART', SPI 5ac3, LEDs [(1, 2, 3), (4, 5, 6)] |

Run: Vaaman FPGA via COM7, sigrok fx2lafw; analyzer 24 MS/s; captures in `C:\Users\sevak\reg31\cap_nlc`.
Decoded with the SDK's independent decoders and device models (tessera.decode, tessera.devices) after putting each capture on the 60 MHz clock grid.

| Demo | Needs | Result | Detail |
|---|---|---|---|
| new_line_coding | analyzer only | PASS | 128 chips expected, found at chip 0 of 128 |
