# The chip finds bugs in other chips

Software teams use property-based testing: make up random cases, and when one fails, cut it down to the
smallest case that still fails. Here the chip does that to an I2C memory on real wires, with no computer in
the loop. It is firmware only: nothing in `src/` was added for it.

| Engine | Program | Job |
|---|---|---|
| 0 | [`debug/hunt_i2c.tas`](../sdk/tessera/programs/debug/hunt_i2c.tas) | makes up traffic, remembers what the memory should hold, checks every byte, shrinks |
| 1 | [`i2c/host.tas`](../sdk/tessera/programs/i2c/host.tas), unchanged | the wire work |
| 2 | free, or [`emulate/i2c_eeprom.tas`](../sdk/tessera/programs/emulate/i2c_eeprom.tas) | plays the memory under test |

An example from the tests: a memory that loses every fifth write in a row. The chip reports *"rewrite bytes
0-15 (four writes), write one more byte at 13, read it back: expected 00, read 7F"*. Then it repeats that case
for ever, and a pin rises at the wrong byte, so a scope can trigger on it.

## How well it works

`campaign.py` breaks the memory program in engine 2 one instruction at a time and runs all three engines in
the chip's Verilog. Level: RTL. Full table: [report.md](report.md).

| | |
|---|---|
| Good memory | no alarm in 400 ms of chip time |
| Broken memories caught | **98 of 111** |
| Of those, the short case repeats | 95 steadily, 3 only once more (the broken memory gets stuck) |
| Not caught, nothing to see on the bus | 7 (words 0, 0, 2, 3, 4, 5, 38: instructions that another one repeats) |
| Not caught, real misses | 6 (below) |

The six misses: a wrong pointer at power-up, before the first write (word 2); answering to another chip's
address (20); wrong only past address 255 (53, 59, 66); and one that never fails twice in the same way (74), which
the program throws away on purpose.

Five faulty memories written in Python, each with one rule broken, are also tried on the chip model
([`test_bug_hunter.py`](../sdk/tests/test_bug_hunter.py)). There the test itself leaves out each remaining step in
turn and checks that the failure goes away.

## Limits

- Addresses 0-15 only, one address byte, and those bytes are overwritten. Up to 28 random steps a case.
- "Shortest" means no single step can be dropped, not that no shorter case exists.
- A fault that comes and goes at random is not chased: every step of the shrinking must fail twice in a row.
- On the FPGA (60 MHz, 22 Dec) with two pull-up resistors and no other part: no false alarm, three of three planted
  faults found ([report](../fpga/vaaman/parts/reports/2026-12-22-60mhz-i2c/hunt_report.md)). With a Pico 2 as the memory, a
  separate device: no false alarm, four of four, each case checked by the Python memories
  ([report](../fpga/vaaman/parts/reports/2026-12-22-60mhz-i2c/hunt_pico_report.md)). Not tried on a real 24C02.

## Run it

```
hunt/build.sh                              # needs Verilator
python3 hunt/campaign.py report.md         # about 7 minutes on two cores
```
