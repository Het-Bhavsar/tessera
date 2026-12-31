# UART with a CP2102, on the ISA v1 build

Vaaman V0.3 at 60 MHz, build `tessera_vaaman_60mhz_isa1_efdfd15_seed0.hex` (ISA v1); Windows bench PC, Pico 2 with `tessera-bridge 3.3`. CP2102 on pins 18, 29 and 27, COM6. `uart.py --port COM7 --uart COM6 --mhz 60`, without the analyzer,
so the check of engine 2's LED frames is not in it.

Earlier the same evening "chip to part" failed at 460,800 and 921,600 baud with exactly 3,648 of 4,096 bytes, the last 448
missing. They were not lost: the first seven reads of 64 bytes came back empty and the bytes arrived later, in order. With
32-byte chunks, or at 115,200 baud, it does not happen, and the parallel test never lost a byte. So it is the adapter's
Windows driver holding data back. `uart.py` now also collects what arrives late.

2026-12-31 21:37:30

| Check | Result | Detail |
|---|---|---|
| 115200 baud, chip to part | PASS | 4096 of 4096 bytes, 0 wrong (0 old bytes discarded before the start) |
| 115200 baud, part to chip | PASS | 4096 of 4096 bytes, 0 wrong |
| 115200 baud, parallel: engine 1 to part | PASS | 57640 counter bytes, 0 wrong |
| 115200 baud, parallel: part to engine 0 | PASS | 37760 of 37760 bytes, 0 wrong |
| 460800 baud, chip to part | PASS | 4096 of 4096 bytes, 0 wrong (3 old bytes discarded before the start) |
| 460800 baud, part to chip | PASS | 4096 of 4096 bytes, 0 wrong |
| 460800 baud, parallel: engine 1 to part | PASS | 230400 counter bytes, 0 wrong |
| 460800 baud, parallel: part to engine 0 | PASS | 51200 of 51200 bytes, 0 wrong |
| 921600 baud, chip to part | PASS | 4096 of 4096 bytes, 0 wrong (425 old bytes discarded before the start) |
| 921600 baud, part to chip | PASS | 4096 of 4096 bytes, 0 wrong |
| 921600 baud, parallel: engine 1 to part | PASS | 461312 counter bytes, 0 wrong |
| 921600 baud, parallel: part to engine 0 | PASS | 53632 of 53632 bytes, 0 wrong |
