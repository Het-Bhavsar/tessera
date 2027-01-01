# SPI both ways on real pins

Vaaman V0.3 at 60 MHz, build `tessera_vaaman_60mhz_isa1_efdfd15_seed0.hex` (ISA v1); Windows bench PC, Pico 2 with `tessera-bridge 3.3`. `spi.py --port COM7 --mhz 60`. Jumpers 5-11, 6-12, 24-14 and 13-25, each checked first by
driving one pin at a time. First time the SPI host reads data in, and the SPI device program runs, on real pins. Both ends are
our own engines.

2027-01-01 14:17:30

| Check | Result | Detail |
|---|---|---|
| mode 0, 1.875 MHz | PASS | 445 of 445 bytes right both ways, 50 frames |
| mode 0, 2.5 MHz | PASS | 427 of 427 bytes right both ways, 50 frames |
| mode 1, 1.875 MHz | PASS | 405 of 405 bytes right both ways, 50 frames |
| mode 1, 2.5 MHz | PASS | 409 of 409 bytes right both ways, 50 frames |
| mode 2, 1.875 MHz | PASS | 416 of 416 bytes right both ways, 50 frames |
| mode 2, 2.5 MHz | PASS | 413 of 413 bytes right both ways, 50 frames |
| mode 3, 1.875 MHz | PASS | 409 of 409 bytes right both ways, 50 frames |
| mode 3, 2.5 MHz | PASS | 412 of 412 bytes right both ways, 50 frames |
| CS_N high: the device hears nothing | PASS | 0 bytes received |
