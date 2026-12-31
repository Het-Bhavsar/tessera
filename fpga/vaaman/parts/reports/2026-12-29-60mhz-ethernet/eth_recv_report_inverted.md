# 10BASE-T from a real network port into the chip

2026-12-29 20:08:08

| Check | Result | Detail |
|---|---|---|
| link | PASS |  |
| receive | FAIL | 0 of 12000 right, 12000 with a checksum error, 0 wrong with a good checksum, 0 twice; 0 frames of the computer's own |
| the link never dropped, the computer never restarted | PASS | up since 2026-12-29 17:43:28 |
| link, full duplex | PASS |  |
| both ways: receive | FAIL | 0 of 12000 right, 12000 with a checksum error, 0 wrong with a good checksum, 0 twice; 0 frames of the computer's own |
| both ways: send | PASS | 12000 of 12000 right, 12000 received, 0 CRC errors |
| both ways: no link drop, no restart | PASS | up since 2026-12-29 17:43:28 |
