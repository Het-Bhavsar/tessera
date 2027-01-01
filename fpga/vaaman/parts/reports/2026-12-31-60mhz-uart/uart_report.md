# UART with a CP2102, on the ISA v1 build

Vaaman V0.3 at 60 MHz, build `tessera_vaaman_60mhz_isa1_efdfd15_seed0.hex` (ISA v1); Windows bench PC, Pico 2 with `tessera-bridge 3.3`. CP2102 on pins 18, 29 and 27, COM6. `uart.py --port COM7 --uart COM6 --mhz 60 --la fx2lafw`, the
analyzer at 8 MS/s for engine 2's LED frames (at 12 MS/s it stopped too early at one of the three speeds).

Earlier the same evening "chip to part" failed at 460,800 and 921,600 baud with exactly 3,648 of 4,096 bytes, the last 448
missing. They were not lost: the first seven reads of 64 bytes came back empty and the bytes arrived later, in order. With
32-byte chunks, or at 115,200 baud, it does not happen, and the parallel test never lost a byte. So it is the adapter's
Windows driver holding data back. `uart.py` now also collects what arrives late.

2026-12-31 22:42:16

| Check | Result | Detail |
|---|---|---|
| 115200 baud, chip to part | PASS | 4096 of 4096 bytes, 0 wrong (1 old bytes discarded before the start) |
| 115200 baud, part to chip | PASS | 4096 of 4096 bytes, 0 wrong |
| 115200 baud, parallel: engine 1 to part | PASS | 57737 counter bytes, 0 wrong |
| 115200 baud, parallel: part to engine 0 | PASS | 40000 of 40000 bytes, 0 wrong |
| 115200 baud, parallel: engine 2 LED frames | PASS | 3476 frames captured, in order with none missing: True, 0 timing errors |
| 460800 baud, chip to part | PASS | 4096 of 4096 bytes, 0 wrong (2 old bytes discarded before the start) |
| 460800 baud, part to chip | PASS | 4096 of 4096 bytes, 0 wrong |
| 460800 baud, parallel: engine 1 to part | PASS | 230912 counter bytes, 0 wrong |
| 460800 baud, parallel: part to engine 0 | PASS | 51776 of 51776 bytes, 0 wrong |
| 460800 baud, parallel: engine 2 LED frames | PASS | 1976 frames captured, in order with none missing: True, 0 timing errors |
| 921600 baud, chip to part | PASS | 4096 of 4096 bytes, 0 wrong (136 old bytes discarded before the start) |
| 921600 baud, part to chip | PASS | 4096 of 4096 bytes, 0 wrong |
| 921600 baud, parallel: engine 1 to part | PASS | 461312 counter bytes, 0 wrong |
| 921600 baud, parallel: part to engine 0 | PASS | 54720 of 54720 bytes, 0 wrong |
| 921600 baud, parallel: engine 2 LED frames | PASS | 3402 frames captured, in order with none missing: True, 0 timing errors |
