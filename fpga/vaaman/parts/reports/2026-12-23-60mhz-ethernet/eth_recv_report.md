# 10BASE-T from a real network port into the chip

Setup: the board, the build and the sending wires of [eth_send_report.md](eth_send_report.md). Added for receiving: a MAX3485
module (an RS-485 transceiver, used as line receiver only) between the jack and pin 9 (`ui[4]`): P1 to A, P2 to B, 100 ohm
between A and B, DE and RE to ground. The far end is the network port of the Vaaman's own Linux computer, 10 Mbit/s, half
duplex for the first part and full duplex for the second.

The signal arrives upside down and rests high. `EthRx(inverted=True)` handles that by configuration; no change to the program
or the chip. Sampled on every clock, 90 % of the pulses on pin 9 are exactly 3 or 6 clocks long, as sent, and all others are one clock off.

**Not every run was clean.** Below is the longest run of `eth_recv.py` as it came out, with its FAIL (`--frames 12000`):

2026-12-23 19:08:56

| Check | Result | Detail |
|---|---|---|
| link | PASS |  |
| receive | PASS | 12000 of 12000 right, 0 with a checksum error, 0 wrong with a good checksum, 0 twice; 0 frames of the computer's own |
| the link never dropped, the computer never restarted | PASS | up since 2026-12-23 18:53:16 |
| link, full duplex | PASS |  |
| both ways: receive | FAIL | 11949 of 12000 right, 51 with a checksum error, 0 wrong with a good checksum, 0 twice; 0 frames of the computer's own |
| both ways: send | PASS | 12000 of 12000 right, 12000 received, 0 CRC errors |
| both ways: no link drop, no restart | PASS | up since 2026-12-23 18:53:16 |

A frame counts as right if its first 64 bytes, its length and its checksum are right (60 to 1,514 bytes and FCS, random).

**The 51 bad frames** were the last 51 of the run, one after the other, about one second. Each was reported with a wrong
checksum, none was taken for good. All that were printed began with the same pattern (`c3c3...8787`), which nobody had sent. The link
stayed up and the sending side was not affected. The next start of the script received 600 of 600.
- Probable cause: the wires were touched at that time. This is what the person at the board remembers; it is not proven.
- A single wrong bit in the receiver's program or registers does not explain it: 1,816 such changes, tried one by one on
  the chip model, never give this pattern.
- A second run followed, with a script that would have recorded the signal at the first bad frame (not in the repository):
  **25,000 of 25,000 right in 592 s**, with engine 1 sending a frame for each one received. What was sent was not checked there.

Before that, short runs lost about 1 frame in 300. The chip holds one frame until the host has read it, and the script
read too late: every loss stood next to a frame of the computer's own or to a pause of the host. The computer now sends the
next frame when the last one has been read, and its own traffic on this port is off.

Not covered here: whole frames over the four-lane link (one lane gives the first 64 bytes), frames at full rate (about 180 per
second here), and a wrong checksum sent on purpose (the MAC always sends the right one; on the model it is noticed).
Sending and receiving overlap on the wire only by chance.
