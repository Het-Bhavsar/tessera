# All three engines at full load for 30 minutes

Vaaman V0.3 at 60 MHz, build `tessera_vaaman_60mhz_isa1_efdfd15_seed0.hex` (ISA v1); Windows bench PC, Pico 2 with
`tessera-bridge 3.3`. Command: `fullload.py --port COM7 --mhz 60 --minutes 30`. `smoke.py --jumper --jumper-in 5` right before: 15 of 15.

All three engines run the same program at once and never wait for the host. On each of them the line coder sends without a
gap, 32 bits every 192 clocks (10 Mbit/s, Manchester), out on a pad and back in from it. On the chip model the CRC unit is busy
67 % of the clocks, and the engine waits (for the coder, the CRC unit or its neighbour) 28 %. What is checked: the docstring of
[`fullload.py`](../fullload.py).

2027-01-01 10:17:42

| Check | Result | Detail |
|---|---|---|
| engine 0 | PASS | blocks 4292, line errors 0, link errors 0, wrong results 0 |
| engine 1 | PASS | blocks 4292, line errors 0, link errors 0, wrong results 0 |
| engine 2 | PASS | blocks 4292, line errors 0, link errors 0, wrong results 0 |
| host link meanwhile | PASS | 3094024 random words written and read back, 0 wrong |
| run | PASS | 30.0 min; per engine 562,561,024 words (18,001,952,768 bits) through coder, pad and decoder, 2,250,244,096 words each way over the links, 9,000,976,384 bytes through the CRC unit |

Would it notice a fault? On the chip model four were planted, and each was reported: a bit flipped in the line coder, one in a
word between two engines, one in the CRC unit, and the same one in the CRC units of all three engines at once.

Not covered: the quad host link, other line codes and bit rates, and whatever differs between an FPGA and the chip (power, heat,
the SRAM macros).
