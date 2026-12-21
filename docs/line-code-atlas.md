# Line Code Atlas

Tessera's line coder takes its wire format from a 16-bit table, loaded at run time. So the list of wire formats the chip can speak is not a menu in the hardware: it is every table. This page counts them, sorts them, and shows that the real Verilog handles each one as the written rules say.

Evidence level: **RTL** (the line coder and line decoder in `src/`, simulated with Verilator). Reproduce with `make -C atlas`.

## What a table is

Each data bit becomes K chips (K = 1 to 4). The chips come from a table entry chosen by {previous bit, this bit}. In level mode a chip is the line level; in toggle mode a 1 chip flips the line. That gives 16 + 256 + 4,096 + 65,536 tables for K = 1 to 4, times 2 modes = **139,808 distinct codings**.

## Result

| | Count |
|---|---|
| Distinct codings | 139,808 |
| Runs through the Verilog coder and decoder (12 set-ups x 9 messages of 32 bits each) | 15,099,264 |
| Runs where the Verilog and the written rules disagree | **0** |
| Codings that carry any data and come back unchanged (classes A and B) | **96,230** |
| ... of those, DC balanced | 6,842 |
| ... of those, with an edge in every bit | 80,034 |
| ... of those, that use the previous bit | 95,764 |
| ... of those, still correct with the sender's clock 5 % fast and 5 % slow | 95,703 |

The "written rules" are four sentences in `atlas/predict.c`, a separate program that shares no code with the Verilog. They predict, for every coding, set-up and message, whether the message comes back. It is a second implementation by the same authors, so it guards against slips in either one, not against a shared misunderstanding; the textbook codes below are the outside check.

## Classes

Worked out for all possible data, not only the test messages.

| Class | Meaning | K=1 | K=2 | K=3 | K=4 | All |
|---|---|---|---|---|---|---|
| A | Any data, no start bit needed | 0 | 26 | 1,406 | 35,684 | 37,116 |
| B | Any data, after one start bit | 0 | 74 | 2,596 | 56,444 | 59,114 |
| C | Decodable, but long runs of some data have no edge (needs bit stuffing or short frames, like NRZ) | 8 | 188 | 2,158 | 20,192 | 22,546 |
| D | Decodable, but a frame cannot be started (no edge in the first two chips) | 0 | 0 | 112 | 2,880 | 2,992 |
| E | Not decodable: two different bits look the same on the wire | 24 | 224 | 1,920 | 15,872 | 18,040 |

The RTL runs match the classes: A 37,116 of 37,116; B 59,114 of 59,114; D 2,992 of 2,992; E 18,040 of 18,040. (Class C depends on the data, so it has no single expected result.)

## Textbook codes found in the atlas

Each code below is written in `atlas/classify.py` as a waveform, straight from its definition. The script then searches for the table that makes that waveform for every 8-bit message. "Chips" lists the four entries {prev,bit} = 00, 01, 10, 11, first chip on the left.

| Code | Used in | K | Mode | Table | Chips | Class | Longest run | DC balanced | Clock 5 % off |
|---|---|---|---|---|---|---|---|---|---|
| NRZ | UART, SPI, CAN | 1 | level | `0x1010` | 0/1/0/1 | C | inf | no | ok |
| NRZ inverted | inverted serial lines | 1 | level | `0x0101` | 1/0/1/0 | C | inf | no | ok |
| NRZ-M (NRZI, 1 = change) | magnetic tape, 100BASE-FX | 1 | toggle | `0x1010` | 0/1/0/1 | C | inf | no | ok |
| NRZ-S (NRZI, 0 = change) | USB, HDLC | 1 | toggle | `0x0101` | 1/0/1/0 | C | inf | no | ok |
| RZ 50 % | optical links | 2 | level | `0x1010` | 00/10/00/10 | C | inf | no | no |
| Manchester (IEEE 802.3) | 10BASE-T Ethernet | 2 | level | `0x2121` | 10/01/10/01 | B | 2 | yes | ok |
| Manchester (G. E. Thomas) | the opposite Manchester convention | 2 | level | `0x1212` | 01/10/01/10 | B | 2 | yes | ok |
| Differential Manchester | Token Ring | 2 | toggle | `0x2323` | 11/01/11/01 | B | 2 | yes | ok |
| Biphase-mark (FM, FM1) | S/PDIF, AES3, floppy FM | 2 | toggle | `0x3131` | 10/11/10/11 | A | 2 | yes | ok |
| Biphase-space (FM0) | UHF RFID tag replies | 2 | toggle | `0x1313` | 11/10/11/10 | A | 2 | yes | ok |
| Miller (delay code, MFM) | floppy and hard disks | 2 | toggle | `0x2021` | 10/01/00/01 | B | 4 | no | ok |
| Pulse width 1/3 and 2/3 | WS2812 LEDs | 3 | level | `0x3131` | 100/110/100/110 | A | 2 | no | ok |
| Pulse width 1/4 and 3/4 | pulse-width links | 4 | level | `0x7171` | 1000/1110/1000/1110 | A | 3 | no | ok |
| RZ 25 % | short-pulse links | 4 | level | `0x1010` | 0000/1000/0000/1000 | C | inf | no | no |

Not expressible as a table (the search finds nothing): CMI (coded mark inversion). Also out of reach by design: codes with three line levels (AMI, MLT-3), block codes (4B5B, 8b/10b), and codes whose bits have different lengths (DCC). Those are done in firmware with the timer instead.

## Codings without a textbook name

Most of the atlas is codings that are in no textbook list we know. These are the first ones it lists that carry any data, are DC balanced, have an edge in every bit, use the previous bit, and survive a clock 5 % off:

| K | Mode | Table | Chips | Longest run | DC swing |
|---|---|---|---|---|---|
| 2 | toggle | `0x1331` | 10/11/11/10 | 2 | 2 |
| 2 | toggle | `0x3113` | 11/10/10/11 | 2 | 4 |
| 3 | toggle | `0x1537` | 111/110/101/100 | 3 | 3 |
| 3 | toggle | `0x1562` | 010/011/101/100 | 3 | 3 |
| 4 | level | `0x3553` | 1100/1010/1010/1100 | 2 | 2 |
| 4 | level | `0x3b2a` | 0101/0100/1101/1100 | 2 | 2 |

## Limits

- The coder and decoder are tested alone here, wired back to back. Pins, the crossbar and firmware are covered by the other tests.
- 9 messages per set-up. The classes do not rest on them: they are worked out for all data, and the 9 messages check that the Verilog follows the same rules.
- Clock tolerance is measured at 5 % only, on the best set-up of each coding.
- Bit stuffing is off in these runs. It is tested separately (USB and CAN tests).
- The full list is `docs/atlas/atlas.csv.gz` (one line per coding).
