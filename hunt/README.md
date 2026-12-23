# The chip finds bugs in other chips

Two programs do this: one knows I2C memories, the other knows no protocol and [compares two units](#a-good-unit-and-a-bad-one).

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

## A good unit and a bad one

Often there is no rule book, only a board that works and one that does not, or last month's firmware and today's.
[`TwinHunter`](../sdk/tessera/protocols/twin.py) takes both, gives them the same random steps, and cuts the first
difference down to the fewest steps. The engines pass words to each other in a ring; the host does nothing.

| Engine | Program | Job |
|---|---|---|
| 0 | [`debug/brain.tas`](../sdk/tessera/programs/debug/brain.tas), 112 words | makes up steps, compares two answers, shrinks. It sees 32-bit words only and has no idea what they mean |
| 1 | [`debug/hands_spi.tas`](../sdk/tessera/programs/debug/hands_spi.tas) or [`hands_uart.tas`](../sdk/tessera/programs/debug/hands_uart.tas) | does each step on the unit under test |
| 2 | the same hands on the good unit, or a model: [`debug/model_spi_ram.tas`](../sdk/tessera/programs/debug/model_spi_ram.tas) | the second opinion |

A new protocol needs new hands, about 70 words, and no change to the brain.

[`test_twin.py`](test_twin.py) runs the chip's Verilog against pairs of devices written in Python
([`units.py`](units.py)), one of each pair with a single rule broken. Afterwards the test plays the reported steps on
fresh devices, and leaves out each step in turn. Level: RTL.

| Faulty unit | Shortest case the chip reported (seed 1) | Chip time |
|---|---|---|
| SPI RAM: a read wraps inside 8 bytes | read 4 bytes at 13 | 32 ms |
| SPI RAM: writing 11 also writes 3 | read address 3 | 31 ms |
| SPI RAM: every third write in a row is lost | write, write 13, read 10-13 | 47 ms |
| SPI RAM: a byte that is the inverse of the one before is stored wrong | write 56, write A9, read | 47 ms |
| SPI FRAM: "write disable" is ignored | enable, disable, read status | 32 ms |
| SPI FRAM: stays open after a write | enable, write, read status | 24 ms |
| SPI FRAM: two status reads in a row open it | read status, three times | 53 ms |
| UART device: the write after an unknown command is lost | unknown command, write, status | 51 ms |
| UART device: never sends the byte 13 | 13 writes, status | 472 ms |
| UART device: register 5 reads as 4 just after 4 was written | write 4, read 5 | 207 ms |
| UART device: status sent twice if nothing changed | status, status | 66 ms |

The one with 13 writes was a surprise: we expected "write 13, read it back". The status answer holds the number of
writes, so after 13 of them it holds the forbidden byte too.

With ten seeds each, 110 hunts: all 110 found the fault, and in 109 no step can be left out. In the other one the
fault depends on a count inside the memory that goes on from run to run, so the case fails only every second time,
and 3 steps too many were kept. Switching the memory's supply between runs cures that, and is tested. The four faulty RAMs are also found with the model in place of the good unit. Pairs of good
units raise no alarm in 100 ms.

Limits: up to 112 steps a case, the fixed ones included. SPI steps are at most 4 bytes out and 4 in, UART steps 3
bytes out. A unit that remembers things between runs needs a reset wire (the brain has a pin for it) or fixed steps
that put it in a known state. The two units may differ in speed, not in what they mean to answer. Not run on the FPGA
yet: [`fpga/vaaman/parts/twin.py`](../fpga/vaaman/parts/twin.py) compares two ESP32 boards with different firmware
([`meter.ino`](../fpga/vaaman/parts/meter/meter.ino)).

## A wire nobody described

[`test_unknown_wire.py`](test_unknown_wire.py) puts everything together. A made-up device talks in a made-up line
code. We tell the chip the first byte of every frame and that the wires rest low. Not the coding, the speed or
the commands.

| Step | What happens | Who does it |
|---|---|---|
| 1. Listen | [`capture/burst.tas`](../sdk/tessera/programs/capture/burst.tas) stamps 192 edges into the engine's own memory, twelve times | chip |
| 2. Find the coding | `tessera.identify` works out the chip time and the 16-bit table | SDK on the host |
| 3. Hear the commands | the table goes into the line decoder, [`line/listen.tas`](../sdk/tessera/programs/line/listen.tas) gives 40 frames; `learn_steps` sees which bits change | chip, then host |
| 4. Speak | [`debug/hands_line.tas`](../sdk/tessera/programs/debug/hands_line.tas) sends a few commands to a good device and gets its answers | chip |
| 5. Attack and shrink | the same brain as above, on a good and a faulty device | chip alone |

With a code of four chips per bit that depends on the bit before, steps 1 to 3 take 21.7 ms of chip time and
find four commands: `W` with 3 bits and a byte, `R` with 3 bits, `S` and `V`. Then each of the four UART faults above is
planted, for example "register 5 reads as 4 just after 4 was written": the chip reports *write B9 to register 4, read
register 5* after 0.9 s. Three codes times four faults: 12 of 12 found and cut down, good pairs silent. Level: RTL.

Are those codes too easy? We let a random generator invent codes, 2 to 4 chips per bit at random speeds; the chip has to
find each one, hear 12 commands and get the right answers to four of its own. The first version managed 47 of 60. What was
wrong, all in the SDK and one program, none in the Verilog: tables that explain anything were ranked too high; a table
shifted by one chip can only be told apart in frames that end in a 1, so the chip now listens longer; a frame after one that
ends in a 1 was sent wrongly; one short frame can look half as fast as it is. The final version: **400 of 400**, the last 100
of them new. The test keeps 40 more.

[`blind/`](blind/README.md) is the same as a blind test: somebody else writes the device and the bug, and publishes a
fingerprint first.

What it cannot do: codes whose first edge comes later than the second chip (the decoder can skip one chip, not two),
or that stay quiet for 7 chips or more in a message; those were left out of the 400. The invented codes are all
level codes. Frames of up to 3 bytes after the first one. Without the first byte it is a guess which pattern means 1.
And two silent devices agree with each other, so step 4 is there to check that a device answers at all.

For the board there is [`fpga/vaaman/parts/unknown_wire.py`](../fpga/vaaman/parts/unknown_wire.py) with a sketch for two ESP32
boards ([`wire_device/`](../fpga/vaaman/parts/wire_device/wire_device.ino)). Not run on the board yet. With `--verilog` the same C++
that goes on the ESP32 is the device, and the chip's Verilog finds its coding, its commands and its bug.

## Run it

```
hunt/build.sh                              # needs Verilator
python3 hunt/campaign.py report.md         # about 7 minutes on two cores
blind/build.sh && cd hunt && PYTHONPATH=../sdk python3 -m pytest test_twin.py test_unknown_wire.py
```
