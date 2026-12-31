# Receiving through one jumper

Vaaman V0.3 at 60 MHz, build `tessera_vaaman_60mhz_isa1_efdfd15_seed0.hex` (ISA v1); Windows bench PC, Pico 2 with `tessera-bridge 3.3`. Jumper from pin 5 (`uo[1]`) to pin 11 (`ui[5]`). `loopback.py --port COM7 --mhz 60 --jumper-in 5`.
First time the chip receives DMX512, infrared and MIDI on a real pin, sets itself to a bit rate it was not given, and names
codes other than FM0. Sender and receiver are both ours.

2026-12-31 21:30:06

| Check | Result | Detail |
|---|---|---|
| DMX512 | PASS | 50 of 50 packets of 12 slots right |
| NEC infrared | PASS | 20 of 20 frames right |
| MIDI | PASS | 200 of 200 messages right at 31,250 baud |
| bit rate not given, 5 Mchip/s | PASS | measured 12 clocks per chip, sent at 12 |
| bit rate not given, 2.4 Mchip/s | PASS | measured 25 clocks per chip, sent at 25 |
| bit rate not given, 0.6 Mchip/s | PASS | measured 100 clocks per chip, sent at 100 |
| bit rate not given, 0.15 Mchip/s | PASS | measured 400 clocks per chip, sent at 400 |
| Manchester (IEEE 802.3) | PASS | found table 0x2121, 2 chips per bit, 24.00 clocks per chip (sent 0x2121, 2, 24); second frame right: True |
| Manchester (G. E. Thomas) | PASS | found table 0x1212, 2 chips per bit, 24.00 clocks per chip (sent 0x1212, 2, 24); second frame right: True |
| Differential Manchester | PASS | found table 0x2323, 2 chips per bit, 24.00 clocks per chip (sent 0x2323, 2, 24); second frame right: True |
| Biphase-mark (FM, FM1) | PASS | found table 0x3131, 2 chips per bit, 24.00 clocks per chip (sent 0x3131, 2, 24); second frame right: True |
| Biphase-space (FM0) | PASS | found table 0x1313, 2 chips per bit, 24.00 clocks per chip (sent 0x1313, 2, 24); second frame right: True |
| Miller (delay code, MFM) | PASS | found table 0x2021, 2 chips per bit, 24.00 clocks per chip (sent 0x2021, 2, 24); second frame right: True |
| Pulse width 1/3 and 2/3 | PASS | found table 0x3131, 3 chips per bit, 24.00 clocks per chip (sent 0x3131, 3, 24); second frame right: True |
| Pulse width 1/4 and 3/4 | PASS | found table 0x7171, 4 chips per bit, 24.00 clocks per chip (sent 0x7171, 4, 24); second frame right: True |
| no name, table 0x1537 | PASS | found table 0x1537, 3 chips per bit, 24.00 clocks per chip (sent 0x1537, 3, 24); second frame right: True |
| no name, table 0x3553 | PASS | found table 0x3553, 4 chips per bit, 24.00 clocks per chip (sent 0x3553, 4, 24); second frame right: True |
