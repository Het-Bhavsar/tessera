# CAN over two SN65HVD230 transceivers

2026-12-21 22:14:47

| Check | Result | Detail |
|---|---|---|
| 125 kbit/s, A to B | PASS | 305 of 305 frames received intact, 305 acknowledged; without a receiver: not acknowledged, as it must be |
| 125 kbit/s, A to B: CANL on the analyzer | PASS | 18 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 18 differ) |
| 125 kbit/s, B to A | PASS | 305 of 305 frames received intact, 305 acknowledged; without a receiver: not acknowledged, as it must be |
| 125 kbit/s, B to A: CANL on the analyzer | PASS | 18 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 18 differ) |
| 125 kbit/s, arbitration | PASS | 300 of 300 rounds: lower identifier first, the other sent again, both received and acknowledged (module A had the lower one 143 times, B 157) |
| 125 kbit/s, arbitration: CANL on the analyzer | PASS | 20 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 20 differ) |
| 250 kbit/s, A to B | PASS | 305 of 305 frames received intact, 305 acknowledged; without a receiver: not acknowledged, as it must be |
| 250 kbit/s, A to B: CANL on the analyzer | PASS | 17 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 17 differ) |
| 250 kbit/s, B to A | PASS | 305 of 305 frames received intact, 305 acknowledged; without a receiver: not acknowledged, as it must be |
| 250 kbit/s, B to A: CANL on the analyzer | PASS | 17 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 17 differ) |
| 250 kbit/s, arbitration | PASS | 300 of 300 rounds: lower identifier first, the other sent again, both received and acknowledged (module A had the lower one 148 times, B 152) |
| 250 kbit/s, arbitration: CANL on the analyzer | PASS | 20 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 20 differ) |
| 500 kbit/s, A to B | PASS | 305 of 305 frames received intact, 305 acknowledged; without a receiver: not acknowledged, as it must be |
| 500 kbit/s, A to B: CANL on the analyzer | PASS | 17 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 1 of 17 differ) |
| 500 kbit/s, B to A | PASS | 305 of 305 frames received intact, 305 acknowledged; without a receiver: not acknowledged, as it must be |
| 500 kbit/s, B to A: CANL on the analyzer | PASS | 18 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 1 of 18 differ) |
| 500 kbit/s, arbitration without ACK | PASS | 300 of 300 rounds: lower identifier first, the other sent again |
| 1000 kbit/s, A to B | PASS | 305 of 305 frames received intact, 305 acknowledged; without a receiver: not acknowledged, as it must be |
| 1000 kbit/s, A to B: CANL on the analyzer | PASS | 17 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 17 differ) |
| 1000 kbit/s, B to A | PASS | 305 of 305 frames received intact, 305 acknowledged; without a receiver: not acknowledged, as it must be |
| 1000 kbit/s, B to A: CANL on the analyzer | PASS | 16 frames decoded, 0 different from what was sent (pulses up to 100 ns ignored; without that 0 of 16 differ) |
| 1000 kbit/s, arbitration without ACK | PASS | 300 of 300 rounds: lower identifier first, the other sent again |

Notes:

- 48 MHz build of main c773eff on the Vaaman; `tessera-bridge 3.1`; two SN65HVD230 modules on header pins 33-40, joined by
  CANH and CANL. 300 random frames or rounds per check, plus five corner frames in each one-way check.
- Every node here is Tessera firmware on one chip and one clock. The transceivers are real parts; the far end is not an
  independent CAN controller, and clock tolerance between nodes is not covered.
- Analyzer channel 7 on module A's CANL, 24 MS/s, the first 0.25 s of each check with a capture: 178 frames decoded from
  the bus wire by `tessera.decode`, all as sent (captures `can_*.vcd` here, signal D6).
- CANL is an analog wire (nominally about 1 V to 2.3 V, not measured) on a digital input, which flickers for one or two samples at most edges. The
  check ignores pulses up to 100 ns; without that, 2 of the 178 frames read wrong. In the run before, without this
  filter, 4 of 184 read wrong; the filter corrects those saved captures too, and the chip had received every frame correctly.
- **Arbitration with ACK at 500 kbit/s failed** in a first run (0 of 10 rounds). There the acknowledging engine shares a
  sender's CAN TX pin, open drain, and that pin needs 1.0 to 1.1 us to rise on the FPGA's weak pull-up (driven: 0.08 us,
  both including input synchronization). The model passes with a 0.75 us rise at the engines and fails with 1.0 us.
  That check now stops at 250 kbit/s. At 500 kbit/s and 1 Mbit/s arbitration was run with driven pins and nobody
  acknowledging. A pull-up resistor on the shared pin should lift the limit; not tried.
- Found by this test: when nobody acknowledges, a sender that lost arbitration sends again 2 bits earlier than the standard
  gap, because it counts 11 recessive bits from the end of the CRC. The CAN programs send no error frames.
