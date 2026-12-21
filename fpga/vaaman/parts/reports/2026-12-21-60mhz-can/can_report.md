# CAN over two SN65HVD230 transceivers

Setup: Vaaman V0.3, 60 MHz build of commit 3cababf (placement seed 4: Efinity Fmax 65.660 MHz, setup +1.437 ns, hold +0.307 ns), Pico 2 with `tessera-bridge 3.1`, reset wire connected. Two SN65HVD230 modules wired as in `parts/can.py`, analyzer on module A's CANL.

2026-12-21 22:27:26

| Check | Result | Detail |
|---|---|---|
| 125 kbit/s, A to B | PASS | 205 of 205 frames received intact, 205 acknowledged; without a receiver: not acknowledged, as it must be |
| 125 kbit/s, A to B: CANL on the analyzer | PASS | 20 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 20 differ) |
| 125 kbit/s, B to A | PASS | 205 of 205 frames received intact, 205 acknowledged; without a receiver: not acknowledged, as it must be |
| 125 kbit/s, B to A: CANL on the analyzer | PASS | 21 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 21 differ) |
| 125 kbit/s, arbitration | PASS | 200 of 200 rounds: lower identifier first, the other sent again, both received and acknowledged (module A had the lower one 97 times, B 103) |
| 125 kbit/s, arbitration: CANL on the analyzer | PASS | 22 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 22 differ) |
| 250 kbit/s, A to B | PASS | 205 of 205 frames received intact, 205 acknowledged; without a receiver: not acknowledged, as it must be |
| 250 kbit/s, A to B: CANL on the analyzer | PASS | 22 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 1 of 22 differ) |
| 250 kbit/s, B to A | PASS | 205 of 205 frames received intact, 205 acknowledged; without a receiver: not acknowledged, as it must be |
| 250 kbit/s, B to A: CANL on the analyzer | PASS | 21 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 21 differ) |
| 250 kbit/s, arbitration | PASS | 200 of 200 rounds: lower identifier first, the other sent again, both received and acknowledged (module A had the lower one 101 times, B 99) |
| 250 kbit/s, arbitration: CANL on the analyzer | PASS | 24 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 2 of 24 differ) |
| 500 kbit/s, A to B | PASS | 205 of 205 frames received intact, 205 acknowledged; without a receiver: not acknowledged, as it must be |
| 500 kbit/s, A to B: CANL on the analyzer | PASS | 21 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 1 of 21 differ) |
| 500 kbit/s, B to A | PASS | 205 of 205 frames received intact, 205 acknowledged; without a receiver: not acknowledged, as it must be |
| 500 kbit/s, B to A: CANL on the analyzer | PASS | 21 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 21 differ) |
| 500 kbit/s, arbitration without ACK | PASS | 200 of 200 rounds: lower identifier first, the other sent again |
| 1000 kbit/s, A to B | PASS | 205 of 205 frames received intact, 205 acknowledged; without a receiver: not acknowledged, as it must be |
| 1000 kbit/s, A to B: CANL on the analyzer | PASS | 21 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 21 differ) |
| 1000 kbit/s, B to A | PASS | 205 of 205 frames received intact, 205 acknowledged; without a receiver: not acknowledged, as it must be |
| 1000 kbit/s, B to A: CANL on the analyzer | PASS | 21 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 21 differ) |
| 1000 kbit/s, arbitration without ACK | PASS | 200 of 200 rounds: lower identifier first, the other sent again |

Notes:

- The limits found at 48 MHz still apply ([report](../2026-12-21-48mhz-can/can_report.md)): every node is an engine of one chip on
  one clock, and arbitration with ACK was run up to 250 kbit/s only.
- 200 random frames or rounds per check, plus five corner frames in each one-way check.
