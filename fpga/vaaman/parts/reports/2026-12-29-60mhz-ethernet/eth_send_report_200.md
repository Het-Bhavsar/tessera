# 10BASE-T into a real network port

2026-12-29 19:59:57

| Check | Result | Detail |
|---|---|---|
| no signal, no link | PASS |  |
| link pulses bring the link up | PASS |  |
| frames arrive byte for byte | PASS | 200 of 200 right, 200 received, 0 CRC errors |
| the link stays up | PASS |  |
| the link is still up | PASS |  |
| a wrong checksum is refused | PASS | 20 sent, 0 delivered, 20 CRC errors |
| no pulses, link lost | PASS |  |
