# 10BASE-T from a real network port into the chip

Setup: the board, the build and the sending wires of [eth_send_report.md](eth_send_report.md), on the
cable and jack Krupal refitted on 29 Dec. For receiving: a MAX3485 module (an RS-485 transceiver,
used as line receiver only) between the jack and pin 9 (`ui[4]`): P1 and P2 to A and B, 100 ohm
between A and B, DE and RE to ground. The far end is the network port of the Vaaman's own Linux
computer, 10 Mbit/s, half duplex for the first part and full duplex for the second.

## The line is no longer upside down

On 23 Dec the signal arrived inverted and resting high, and `EthRx(inverted=True)` handled it. After
the rework it arrives the right way up: **`--not-inverted`**, which is configuration only - no change
to the program or the chip. A and B are evidently the other way round now.

With the old setting the run failed in a way worth recording, because it does not look like a wiring
fault: **0 of 12,000** frames right, every one of them reported with a checksum error - not lost,
not silent. Frames arrived at the right rate and with plausible lengths. What gave it away is that
the corruption is *deterministic*: in all ten damaged frames printed, the first 8 bytes are
bit-identical (`ffffffffdf7f97f4`), and bytes 9 and 10 are constant within each half of the run.
Payload and length differ from frame to frame, so analogue noise cannot produce that; the receiver
was arming at the wrong point in every frame and then decoding the rest off by a fixed amount. The
wrong polarity therefore mis-decodes rather than fails, which is easy to mistake for bad signal
quality. That run is kept as [eth_recv_inverted.log](eth_recv_inverted.log) and
[eth_recv_report_inverted.md](eth_recv_report_inverted.md).

How it was settled, before touching any wire: [polarity_probe.py](polarity_probe.py) configures the
receiving engine each way in turn and sends 30 frames to each. `inverted=True` gave 29 frames, 0
right, heads beginning `ffffffffdf7f97f4`; `inverted=False` gave 29 frames, 16 right, heads beginning
`ffffffffffff0200` - the real destination and source addresses. Three facts ruled the software out
first: `src/` is unchanged since the commit the bitstream was built from (efdfd15), `eth/rx.tas` is
unchanged since 20 Dec, and `eth_recv.py --model` still passes 2 of 2.

## The run

`eth_recv.py --mhz 60 --frames 12000 --not-inverted`, the whole of it, as it came out:

2026-12-29 20:17:55

| Check | Result | Detail |
|---|---|---|
| link | PASS |  |
| receive | PASS | 12000 of 12000 right, 0 with a checksum error, 0 wrong with a good checksum, 0 twice; 0 frames of the computer's own |
| the link never dropped, the computer never restarted | PASS | up since 2026-12-29 17:43:28 |
| link, full duplex | PASS |  |
| both ways: receive | FAIL | 11995 of 12000 right, 5 with a checksum error, 0 wrong with a good checksum, 0 twice; 0 frames of the computer's own |
| both ways: send | PASS | 12000 of 12000 right, 12000 received, 0 CRC errors |
| both ways: no link drop, no restart | PASS | up since 2026-12-29 17:43:28 |

A frame counts as right if its first 64 bytes, its length and its checksum are right (60 to 1,514
bytes and FCS, random).

**Half duplex: 12,000 of 12,000, nothing damaged, nothing lost.** Better than any 23 Dec run, which
lost about 1 in 300 before the host-pacing fix and had one burst of 51 bad frames.

**Full duplex: 5 of 12,000 damaged**, so that check is a FAIL. These five are not a burst - they are
spread through the run (frames 12711, 14811, 20792, 20797 and 22437, over about 10 minutes) - and
they are unlike the 51 of 23 Dec in a second way: each one's header decodes perfectly, destination,
source, EtherType and frame number all right, and only the checksum fails. So the receiver kept
lock; single bits late in the frame were wrong.

All five are long frames: 473 to 1,504 bytes, when about 39 % of the frames sent are that long
(lengths are drawn from 60, 61, 64, 128, 512, 1,514 and one random value). Five out of five by chance
is about 1 in 100, so this is suggestive, not settled. A longer frame is on the wire longer and so
more exposed to whatever interferes.

> **Corrected 31 Dec:** the cause given below does not hold. The script left the computer's port in half duplex, and it cut
> its own frames short: [31 Dec report](../2026-12-31-60mhz-ethernet/eth_recv_report.md).

Probable cause, not proven: the chip's own transmitter. Half duplex, where the chip stays quiet
while a frame comes in, gave 0 in 12,000; full duplex, where engine 1 drives TD+/TD- on the same jack
throughout, gave 5 in 12,000 - about 1 in 2,400. The two pairs share the jack and hand wiring, and
the short between the P2 and P3 resistors found on 29 Dec shows how close those nets physically are.
Sending was unaffected either way: 12,000 of 12,000 arrived byte for byte at the computer with 0 CRC
errors at its MAC, while all this was going on.

What to try next, in order: separate the receive wires from the transmit wires, check the 100 ohm
across A and B, and record pin 9 with the analyser during a long frame while the chip transmits. A
Saleae capture would settle the cause; nothing here does.

Not covered: whole frames over the four-lane link (one lane gives the first 64 bytes), frames at full
rate (about 45 per second here), and a wrong checksum sent on purpose (the computer's MAC always
sends the right one; on the model it is noticed).
