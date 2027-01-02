# CAN over two SN65HVD230 transceivers, ISA v1 build

Vaaman V0.3 at 60 MHz, build `tessera_vaaman_60mhz_isa1_efdfd15_seed0.hex`; Windows bench PC, Pico 2 with `tessera-bridge 3.3`, Saleae
Logic on CANL. `can.py --port COM7 --mhz 60 --la fx2lafw --la-rate 12000000 --no-trigger --retries 12`. Both nodes are engines of one chip
on one clock. No pull-up resistors on the CAN TX pins.

2027-01-02 19:29:58

| Check | Result | Detail |
|---|---|---|
| 125 kbit/s, A to B | PASS | 205 of 205 frames received intact, 205 acknowledged; without a receiver: not acknowledged, as it must be |
| 125 kbit/s, A to B: CANL on the analyzer | PASS | 20 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 1 of 20 differ) |
| 125 kbit/s, B to A | PASS | 205 of 205 frames received intact, 205 acknowledged; without a receiver: not acknowledged, as it must be |
| 125 kbit/s, B to A: CANL on the analyzer | PASS | 19 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 19 differ) [6 capture attempts] |
| 125 kbit/s, arbitration | PASS | 200 of 200 rounds: lower identifier first, the other sent again, both received and acknowledged (module A had the lower one 97 times, B 103) |
| 125 kbit/s, arbitration: CANL on the analyzer | PASS | 20 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 20 differ) [2 capture attempts] |
| 250 kbit/s, A to B | PASS | 205 of 205 frames received intact, 205 acknowledged; without a receiver: not acknowledged, as it must be |
| 250 kbit/s, A to B: CANL on the analyzer | PASS | 20 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 20 differ) |
| 250 kbit/s, B to A | PASS | 205 of 205 frames received intact, 205 acknowledged; without a receiver: not acknowledged, as it must be |
| 250 kbit/s, B to A: CANL on the analyzer | PASS | 20 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 20 differ) |
| 250 kbit/s, arbitration | PASS | 200 of 200 rounds: lower identifier first, the other sent again, both received and acknowledged (module A had the lower one 101 times, B 99) |
| 250 kbit/s, arbitration: CANL on the analyzer | PASS | 20 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 20 differ) [2 capture attempts] |
| 500 kbit/s, A to B | PASS | 205 of 205 frames received intact, 205 acknowledged; without a receiver: not acknowledged, as it must be |
| 500 kbit/s, A to B: CANL on the analyzer | PASS | 22 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 22 differ) [4 capture attempts] |
| 500 kbit/s, B to A | PASS | 205 of 205 frames received intact, 205 acknowledged; without a receiver: not acknowledged, as it must be |
| 500 kbit/s, B to A: CANL on the analyzer | PASS | 21 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 21 differ) |
| 500 kbit/s, arbitration without ACK | PASS | 200 of 200 rounds: lower identifier first, the other sent again |
| 1000 kbit/s, A to B | PASS | 205 of 205 frames received intact, 205 acknowledged; without a receiver: not acknowledged, as it must be |
| 1000 kbit/s, A to B: CANL on the analyzer | PASS | 21 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 21 differ) [12 capture attempts] |
| 1000 kbit/s, B to A | PASS | 205 of 205 frames received intact, 205 acknowledged; without a receiver: not acknowledged, as it must be |
| 1000 kbit/s, B to A: CANL on the analyzer | PASS | 20 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 20 differ) |
| 1000 kbit/s, arbitration without ACK | PASS | 200 of 200 rounds: lower identifier first, the other sent again |

"Capture attempts": the analyzer often stops before the first frame at this rate. Only a recording without one whole frame is repeated,
never one that was read wrongly.

**Arbitration with ACK above 250 kbit/s still fails**, as on 21 Dec: 0 of 200 rounds at 500 kbit/s and at 1 Mbit/s. The pin that two
engines share is open drain and rises on the FPGA's weak pull-up only. Not retried with 4.7 kOhm.

**An earlier run at 8 MS/s read 3 of 206 frames wrongly**, one in each of three recordings, while the receiving engine got all of them right.
Two had a pulse of one sample (125 ns) next to an edge; the check ignores pulses up to 100 ns, which one sample exceeds below 10 MS/s.
The third, at 1 Mbit/s, had its last low pulse 250 ns (two samples) short; the cause was not established. It did not come back in
254 more frames at 1 Mbit/s and 12 MS/s, none of them wrong.
