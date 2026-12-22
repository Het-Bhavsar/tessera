# I2C with the Pico 2

Setup: as in [hunt_report.md](hunt_report.md), with `tessera-bridge 3.2` and two more wires: Pico GP16 to SDA, GP17 to SCL.
The far end is the I2C block inside the RP2350, on the Pico's own clock. The same Pico carries the USB bridge.
`i2c.py --mhz 60`, 200 rounds of 1 to 8 random bytes per check. Four runs, all the same.

2026-12-22 22:53:15

| Check | Result | Detail |
|---|---|---|
| 100 kHz, Tessera calls a wrong address | PASS | 0 of 200 acknowledged |
| 100 kHz, Tessera to Pico and back | PASS | 200 of 200 rounds right; 0 of 256 bytes wrong in the Pico's memory, read over USB |
| 100 kHz, Pico calls a wrong address | PASS | 0 of 200 acknowledged |
| 100 kHz, Pico reads Tessera's memory | PASS | 0 of 256 bytes wrong |
| 100 kHz, Pico to Tessera and back | PASS | 200 of 200 rounds right; 0 of 256 bytes wrong at the end |
| 400 kHz, Tessera calls a wrong address | PASS | 0 of 200 acknowledged |
| 400 kHz, Tessera to Pico and back | PASS | 200 of 200 rounds right; 0 of 256 bytes wrong in the Pico's memory, read over USB |
| 400 kHz, Pico calls a wrong address | PASS | 0 of 200 acknowledged |
| 400 kHz, Pico reads Tessera's memory | PASS | 0 of 256 bytes wrong |
| 400 kHz, Pico to Tessera and back | PASS | 200 of 200 rounds right; 0 of 256 bytes wrong at the end |
