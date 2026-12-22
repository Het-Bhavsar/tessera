# 10BASE-T into a real network port

Setup: Vaaman at 60 MHz (ISA v1 build, RTL efdfd15, seed 0). TD+ = pin 32 (`uio[4]`), 47 ohm and 100 nF in series, to P3 of a
HanRun HR911105A jack; TD- = pin 36 (`uio[5]`), 47 ohm, to P6. A straight cable to the network port of the Vaaman's own
Linux computer (RTL8211E transceiver, RK3399 MAC), set to 10 Mbit/s half duplex. The frames are taken with tcpdump, the
checksum errors are the MAC's own counter. `eth_send.py --mhz 60`, three runs, all the same.

A first run of the script failed the checksum check: it stopped the link pulses before that part, so the link was down when
the 20 frames left. The script now keeps the pulses going. Sending only: nothing is received by the chip here.

2026-12-23 00:09:15

| Check | Result | Detail |
|---|---|---|
| no signal, no link | PASS |  |
| link pulses bring the link up | PASS |  |
| frames arrive byte for byte | PASS | 200 of 200 right, 200 received, 0 CRC errors |
| the link stays up | PASS |  |
| the link is still up | PASS |  |
| a wrong checksum is refused | PASS | 20 sent, 0 delivered, 20 CRC errors |
| no pulses, link lost | PASS |  |
