# UART with a CP2102 adapter

Setup: Vaaman V0.3, 60 MHz build of commit 3cababf (placement seed 4: Efinity Fmax 65.660 MHz, setup +1.437 ns, hold +0.307 ns), Pico 2 with `tessera-bridge 3.1`, reset wire connected. CP2102 on header pins 18, 27 and 29.

2026-12-21 22:26:36

| Check | Result | Detail |
|---|---|---|
| 115200 baud, chip to part | PASS | 4096 of 4096 bytes, 0 wrong (0 old bytes discarded before the start) |
| 115200 baud, part to chip | PASS | 4096 of 4096 bytes, 0 wrong |
| 115200 baud, parallel: engine 1 to part | PASS | 57600 counter bytes, 0 wrong |
| 115200 baud, parallel: part to engine 0 | PASS | 46720 of 46720 bytes, 0 wrong |
| 115200 baud, parallel: engine 2 LED frames | PASS | 2250 frames captured, in order with none missing: True, 0 timing errors |
| 460800 baud, chip to part | PASS | 4096 of 4096 bytes, 0 wrong (21 old bytes discarded before the start) |
| 460800 baud, part to chip | PASS | 4096 of 4096 bytes, 0 wrong |
| 460800 baud, parallel: engine 1 to part | PASS | 230912 counter bytes, 0 wrong |
| 460800 baud, parallel: part to engine 0 | PASS | 69952 of 69952 bytes, 0 wrong |
| 460800 baud, parallel: engine 2 LED frames | PASS | 2250 frames captured, in order with none missing: True, 0 timing errors |
| 921600 baud, chip to part | PASS | 4096 of 4096 bytes, 0 wrong (67 old bytes discarded before the start) |
| 921600 baud, part to chip | PASS | 4096 of 4096 bytes, 0 wrong |
| 921600 baud, parallel: engine 1 to part | PASS | 461760 counter bytes, 0 wrong |
| 921600 baud, parallel: part to engine 0 | PASS | 76992 of 76992 bytes, 0 wrong |
| 921600 baud, parallel: engine 2 LED frames | PASS | 2250 frames captured, in order with none missing: True, 0 timing errors |

Notes:

- The far end is a CP2102 on the Mac's own clock. "Old bytes discarded" are bytes the adapter or its driver delivered before the test
  started; see the 48 MHz report's open observation. The analyzer captures are not committed (size).
