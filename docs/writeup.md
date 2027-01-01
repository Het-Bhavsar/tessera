# Tessera: a chip that debugs other hardware by itself

*Write-up for the Jane Street × Tiny Tapeout protocol emulator ASIC competition, by Het Bhavsar and Krupal Virani.*

*Every result carries its level. `RTL`: our Verilog in simulation. `GL`: the netlist of the finished layout in
simulation. `formal`: proven for all inputs. `FPGA`: on a board. There is no silicon yet.*

One of our simulated test devices has a bug: it never sends the byte 13. We expected Tessera to report "write 13, read it back".
It reported thirteen writes and one status request. The status answer holds the number of writes, so after thirteen of
them it holds the forbidden byte too. We had not thought of that. The chip found it in half a second of its own time, with
no computer involved.

Tessera is a protocol emulator: three small processors that control 20 pins, with a programmable line coder and
checksum unit each. Thirty protocols run on it as programs. This page is about what that flexibility is good for,
how it works, and how far each claim has been tested.

## 1. What it does

**Connect a unit that works and one that does not.** Two boards, or last month's firmware and today's. Tessera sends both
the same random traffic and compares the answers. When they differ, it removes steps and simplifies values, trying each
change on the units themselves, until nothing more can go. What is left is a short sequence in which every step is needed.
Then it repeats that sequence for ever, with a trigger pin for an oscilloscope.

![One hunt, run by run](images/hunt_run.png)

*The hunt from the first paragraph, each dot one run on the device. The first case that fails does so at its 27th step.
By 250 ms it is down to 14; the rest of the time goes into showing that none of the 14 can be left out. `RTL`, drawn by
[`hunt_run.py`](figures/hunt_run.py) from what the device saw.*

**It also works on a wire nobody described.** We tell it the first byte of a frame and that the wire rests low. It
listens, finds the line code and the speed, hears which commands exist, speaks them itself, and then goes hunting. Our
software on the computer does the search for the code; everything on the wire, and the whole hunt, is the chip's work.

| What we tried | Result | Level |
|---|---|---|
| Good unit against bad unit: 11 faults planted in SPI RAMs, SPI FRAMs and a UART device | 11 of 11 found and cut down; good pairs raise no alarm | `RTL` |
| The same, ten random seeds each | 110 of 110 found; in 109 no step can be left out | `RTL` |
| Unknown wire: 3 made-up line codes × 4 faults | 12 of 12 | `RTL` |
| Unknown wire: line codes invented by a random generator | 400 of 400 worked out and spoken | `RTL` |
| I2C memory against the chip's own copy: one instruction changed or removed, 111 ways | 98 caught; 7 of the 13 missed change nothing on the bus, 6 are real misses | `RTL` |
| The same hunter against a separate device, a Pico 2 playing a faulty memory | 4 of 4 found, no false alarm | `FPGA` |

A Python program plays every reported sequence on a fresh copy of the device, then leaves out each step in turn. The
chip is right only if the full sequence shows the fault and leaving out any one step hides it. So far only the I2C hunter has run on the board;
the scripts for two units and for the unknown wire are ready. Details and limits: [hunt/](../hunt/README.md).

## 2. How it works

The three processors ("engines") form a ring. Words pass from one to the next without the host.

| Engine | Job | Size |
|---|---|---|
| 0, the brain | makes up steps, compares two answers, shrinks | 112 instructions |
| 1, the hands | does each step on the unit under test | 48 to 74 instructions |
| 2, the second opinion | the same hands on the good unit, or a small model of it | the same, or 61 for a serial RAM |

**The brain knows no protocol.** A step is a 32-bit word. Only the hands know that it means "write 5A to address 7". That
is why the brain that hunts in an SPI memory also hunts on a line code invented a second ago. A new protocol
needs new hands, not a new brain.

Shrinking is simple: go through the steps from last to first, try each without it, keep the change if the answers
still differ; then the same with values set to zero; stop when a whole pass changes nothing. Two details took us longer:

- **Real devices remember.** What one try leaves behind can decide the next. So every try is played twice and only the
  second counts, and a reset pin can pulse before each run. A fault that still fails only every other time is the one
  case in 110 where three steps too many were kept.
- **Two silent devices agree with each other.** If our frames are wrong, both units ignore them and no difference ever
  shows. So the hunt starts by checking that a device answers at all. This caught a real mistake of ours.

Each part of the chip has a job here. The checksum unit doubles as the random number generator. The engines' memory holds
the steps, the variables and the captured edges. The line coder is what lets a program speak a code that did not exist when
the chip was designed.

## 3. The chip

Every wire protocol answers four questions. Tessera has a programmable answer to each.

| Question | Mechanism |
|---|---|
| When does a bit move? | `waitt`: wait until a shared clock counter reaches T, then add to T. Edges land on an exact grid, whatever path the program took |
| What does a bit look like? | a 16-bit table: each bit becomes 1 to 4 time slots, chosen by the bit and the one before. The receiver reads the same table backwards |
| Did it arrive intact? | a checksum unit of any width up to 32 bits, polynomial and bit order, that can listen to the line coder directly |
| What do the bits mean? | a program: 16 instruction types, timing that never depends on data |

![Block diagram](images/architecture.png)

Three engines, each with 256 words of memory for program and data; 24 pins, 4 of them for the host link; 8 × 4 tiles.
More: [architecture](architecture.md), [instruction set](isa.md).

### How it differs from the PIO in a Raspberry Pi chip

PIO showed that pins deserve their own small processors, and it is what we measured ourselves against.

| | RP2350 PIO | Tessera |
|---|---|---|
| Program | 32 instructions, shared by 4 state machines | 256 instructions for each engine |
| Data memory for programs | none beyond the FIFOs | 1 KB per engine, shared with its program |
| Timing | counted instruction by instruction | absolute: wait until time T |
| Line code | written out in instructions | a table in hardware, both directions |
| Checksum | elsewhere, such as the CPU | in the engine, on the wire bits |
| Words from one program to another | through the CPU or DMA | links between engines |
| How many | 12 state machines | 3 engines |

PIO is ahead in important ways: it exists in silicon, runs faster, has four times as many machines, and sits next to two CPU
cores. A PIO program is also shorter for a simple protocol. What does not fit in 32 shared instructions is a program that
thinks: the brain above is 112. PIO figures: RP2350 datasheet, chapter 11.

## 4. Protocols it was not designed for

The engines could run their first protocols on 17 December. Since then 27 were added, and `src/` did not change for any of
them. It did change for speed, for buffers and, on 22 December, to give programs data memory and links. WS2812 LEDs, for example, took one table value and ten instructions ([how, and all protocols](protocols.md)).

A list we chose ourselves proves little, so we tried four ways to be judged by somebody else:

- **A random draw.** We published the list of all 29 wire protocols that sigrok decodes and Tessera did not have, then let a
  public random number pick eight. All eight run, read back by sigrok: S/PDIF, AUD, Morse, AC'97, Microwire,
  USB Power Delivery, Commodore IEC and HDMI-CEC (`RTL`, [blind/](../blind/README.md)).
- **Linux.** One engine is a USB mouse, one is a network station, each from its own memory. A real Linux kernel enumerates the
  mouse and pings the station (`RTL`; [linux/](../linux/README.md)). A real computer's network port also pings the station
  on the board (`FPGA`, [report](../fpga/vaaman/parts/reports/2026-12-31-60mhz-ethernet/eth_ping_report.md)). Against our own far ends both also pass at `GL`.
- **Every line code there is.** The table has 16 bits, so all of it can be tried. All 139,808 distinct codes went through the
  Verilog coder and decoder and were compared with four rules written separately: no differences in 15 million runs
  (`RTL`, [atlas](line-code-atlas.md)).
- **Real hardware.** At 60 MHz on a Vicharak Vaaman: 200 of 200 Ethernet frames right in a real network port, 48,949 of 49,000 right from it (51 bad in one second, all noticed, probably a touched wire), 200 of 200 I2C
  rounds in each direction with a Pico 2. The version before this one passed 13 protocol demos, a USB-serial adapter and two
  CAN transceivers there (`FPGA`, [fpga/](../fpga/README.md)).

22 protocols, everything we chose ourselves, also pass at `GL`.

## 5. How we know the chip is right

**The layout does what the Verilog says, proven.** Tests on the final netlist only show the cases they try. We cut both designs
at the flip-flops, where what is left is plain logic, and let a solver compare them for every state and input: 4,564 points, all
equal (`formal`). It also turned up something we had not checked. Our Verilog promises synthesis that only one
decoded instruction is active at a time, and the netlist relies on that promise. So the proof now covers the
promise too. A check that cannot fail is worth nothing: we changed one gate or swapped two wires in 100 netlists, and all 100 were
refused. It runs after every layout ([formal/netlist](../formal/netlist/README.md)).

| Also | Result | Level |
|---|---|---|
| A reference model in Python, compared with the Verilog at every clock over random programs | 200 programs, 397,881 instructions, no difference | `RTL` |
| 66 tests with far ends written from each protocol's specification, never from our own tables | all pass | `RTL` |
| The same tests on the netlist | 65 pass, 1 left out because it needs internal signals | `GL` |
| Properties of the FIFO, checksum unit, line coder and decoder | 6 proofs; the coder-to-decoder one is bounded | `formal` |

**What the tests found.** The most useful results were the ones that went against us:

- On the board, a slow I2C clock edge was read as two edges. In simulation all edges had been perfect; now they are not.
- "200 of 200 invented line codes" was our first claim for the unknown wire. The test read back a byte that ends in 0, and
  that hid a mistake: after a frame ending in 1, the next one was sent wrongly. The first device written for a
  [blind test](../hunt/blind/README.md) exposed it. We fixed it, made the test harder, and found two more.
- A first layout ran at 45 MHz in the worst case, because the memory's slow output sat in every path.

The full list: [verification.md](verification.md).

## 6. The layout

60 MHz with margin in every corner: 62.5 MHz at 1.08 V and 125 °C. No design-rule errors, layout matches netlist, precheck
passes, 69.4 % of the area used. The line coders, decoders and checksum units, which make the chip flexible, are about a tenth
of the logic. We wanted four engines; the tiles have four routing layers, and four did not route. The way there, step by
step: [physical-design.md](physical-design.md).

![Routed layout](images/layout.jpg)

## 7. How AI was used

Claude wrote most of the code, tests and documents, under our direction. That is why the checks above lean on things it did
not write: sigrok, a Linux kernel, a network port, a SAT solver, a public random number, and the layout flow. The board work was
done by Krupal, with Claude Code. Entry by entry, with how each was checked: [ai-use.md](ai-use.md).

## 8. What it cannot do, and what is missing

- No silicon yet. On the board not yet: two units compared, the unknown wire, USB on a real computer, the
  fast host link.
- The hunter finds differences in answers. It does not see a fault that never changes an answer, and it can only attack
  with the kinds of commands it was given or has heard.
- Unknown wire: 1 to 3 bytes after the first; the first edge must come in the first two time slots; at most 6 quiet slots
  in a message. Block codes such as 8b/10b, and three-level codes, do not fit the table.
- During a stress run on the board the chip was once found reset, after 16 minutes. We suspect the wiring and have not shown it.
  Two later runs of 30 minutes, one with all three engines at full load, passed without a reset.
- 10BASE-T needs a clock within 100 ppm. Tiny Tapeout measured its demo board at +92 ppm: too close. Use a separate oscillator.
- USB and Ethernet need outside parts for the electrical levels. The USB mouse leaves two standard requests unanswered,
  so it could not be certified.
- Memory is lost at power-off and when another design on the shuttle is selected.

## Where everything is

| The competition asks for | Here |
|---|---|
| RTL, tests, layout and precheck | [`src/`](../src/), [`test/`](../test/), [CI](https://github.com/Het-Bhavsar/tessera/actions/workflows/gds.yaml) |
| Architecture and instruction set | [architecture.md](architecture.md), [isa.md](isa.md) |
| Assembler, toolchain, example programs | [`sdk/`](../sdk/README.md), [`sdk/tessera/programs/`](../sdk/tessera/programs/README.md) |
| Verification approach | section 5, [verification.md](verification.md) |
| AI use | section 7, [ai-use.md](ai-use.md) |

`./check_all.sh` runs the checks on one computer.
