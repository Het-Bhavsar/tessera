# Why are a few frames damaged when both sides send?

Vaaman V0.3 at 60 MHz, build `tessera_vaaman_60mhz_isa1_efdfd15_seed0.hex` (ISA v1); Windows bench PC, Pico 2 with `tessera-bridge 3.3`. Wires as on 29 Dec, `--not-inverted`.

**The damaged frames most likely leave the computer damaged. The chip receives correctly and notices every one.**

`eth_recv.py --frames 12000 --not-inverted`, twice:

| Run | One way | Both ways at once | Failed transmissions counted by the computer's port |
|---|---|---|---|
| [1](eth_recv_run1.log) | 12,000 of 12,000 | 11,997 of 12,000: FAIL | not recorded per phase; the counter stood at 2 afterwards, against 3 damaged frames |
| [2](eth_recv_run2.log) | 12,000 of 12,000 | 11,998 of 12,000: FAIL | one way 0, both ways **2** |

What points at the computer:

- Every damaged frame, here and on 29 Dec, arrived **short** with a perfect start: 755 bytes of 1,518, 59 of 842. A frame its
  sender gives up on looks like that.
- In run 2 the port's own error count (`tx_errors`) matches the damage in both phases.
- The chip's sending did not reproduce it. [`eth_duplex.py`](../../eth_duplex.py), 1,514-byte frames in, full duplex:

| Meanwhile the chip | Frames not right |
|---|---|
| sends link pulses only | 0 of 4,000 |
| sends frames without a pause into the jack | 0 of 4,000 |
| sends the same to two pins that are not wired | 0 of 4,000 |
| is loaded with a new frame during each reception, sent into the jack | 0 of 6,000 |
| the same to the two pins that are not wired | 0 of 6,000 |

So the cause given as probable on 29 Dec, interference at the jack, does not hold. What is not explained: the third damaged
frame of run 1 (if the counter covers all of it), and why the computer's port fails at all. Its underrun counter stayed at 0. The full test also records
the chip's frames with tcpdump on that computer, which `eth_duplex.py` does not; that was not separated out.
