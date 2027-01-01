<div align="center">

# Tessera

**One chip that can speak many wire protocols. You load a protocol as a program; nothing is hard-wired.**

[![gds](../../workflows/gds/badge.svg)](../../actions/workflows/gds.yaml)
[![test](../../workflows/test/badge.svg)](../../actions/workflows/test.yaml)
[![formal](../../workflows/formal/badge.svg)](../../actions/workflows/formal.yaml)
[![fpga](../../workflows/fpga/badge.svg)](../../actions/workflows/fpga.yaml)
[![pico2-bridge](../../workflows/pico2-bridge/badge.svg)](../../actions/workflows/pico2-bridge.yaml)
[![docs](../../workflows/docs/badge.svg)](../../actions/workflows/docs.yaml)

[Interactive explainer](https://tessera-chip.github.io/) ([mirror](https://het-bhavsar.github.io/tessera/)) · [Write-up](docs/writeup.md) · [Architecture](docs/architecture.md) · [Instruction set](docs/isa.md) ·
[Verification](docs/verification.md) · [Decisions](docs/decisions.md) · [FPGA](fpga/README.md) · [SDK](sdk/README.md)

</div>

---

## What is this?

Electronics talk to each other over wires using agreed rules called protocols: UART, SPI, I2C, CAN,
USB and many more. Most chips have a fixed circuit for each protocol they support. If a protocol is
not built in, the chip cannot use it.

Tessera is different. It has three small processors ("engines") that control the pins directly, plus
three helper blocks that every protocol needs. A protocol is a short program and a few settings. To
support a new protocol, you write a new program; the chip itself does not change.

It is our entry to Jane Street's
[protocol emulator ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/),
built through [Tiny Tapeout](https://tinytapeout.com) on IHP's 130 nm process. The team is [Het Bhavsar](https://hetbhavsar.com)
and [Krupal Virani](https://krupalvirani.com).

## How it works

Every wire protocol has to answer four questions. Tessera has a programmable answer for each one.

| Question | What Tessera has | Example |
|---|---|---|
| **When** does each bit go out? | A clock counter shared by all engines. A program says "wait until time T", so every edge lands at an exact time. | A 3 Mbaud UART and a 38 kHz infrared signal use the same instruction. |
| **What does a bit look like** on the wire? | A line coder that turns each bit into a short pattern, set by a 16-bit table. The receiver reads the same table backwards. | Manchester, NRZI and the WS2812 LED format are just different table values. All 139,808 possible formats are listed and tested in the [Line Code Atlas](docs/line-code-atlas.md). |
| **Did the message arrive intact?** | A checksum (CRC) unit you can set to any size and formula. | The same unit does CAN's CRC-15, USB's CRC-5 and Ethernet's CRC-32. |
| **What do the bits mean?** | The engine's program: 16 instruction types; most take one clock tick, jumps two, memory reads and writes three. | Start bits, addresses, acknowledgements, packet headers. |

![Block diagram](docs/images/architecture.png)

## Key numbers

| | |
|---|---|
| Chip area | 8 × 4 Tiny Tapeout tiles: 1.72 mm × 0.71 mm |
| Process | IHP SG13CMOS5L, 130 nm, 1.2 V core |
| Engines | 3, each with 1 KB of its own memory (256 words) for program and data |
| Clock | 60 MHz, checked at the worst case (1.08 V, 125 °C): it would run up to 62.5 MHz |
| Pins | 24: 4 for the link to the computer, 20 for protocols, shared by all three engines (the fast 4-lane link borrows 6 of them while it is on) |
| Connection to a computer | SPI at up to 7.5 MHz through a Raspberry Pi Pico 2: one lane (~5.5 Mbit/s) or four lanes (~18.5 Mbit/s) |
| Layout checks | 0 design-rule errors, layout matches the circuit, Tiny Tapeout's final check passes |

## Working with no computer attached

Since 22 December a program can read and write its engine's memory, change its own settings, do
arithmetic between registers and hand words to another engine. So the chip can remember things and
answer by itself. Tested with the host link silent, in the Python model, the Verilog and (all but the
bug hunters and the unknown wire) the final chip netlist:

| The chip acts as | What we tested |
|---|---|
| **USB mouse** (low speed) | **a real Linux kernel** finds it, loads its normal mouse driver and reads 80 movements, none lost or changed |
| **Network station** (10BASE-T) | **a real Linux kernel** finds it with ARP, pings it, and gets its UDP packets back unchanged. On the FPGA a real computer's network port did the same: 1,400 of 1,400 pings ([report](fpga/vaaman/parts/reports/2026-12-31-60mhz-ethernet/eth_ping_report.md)) |
| **Bug hunter** | finds a fault in an I2C memory and cuts it down to the fewest steps, with no computer: 98 of 111 broken memories caught, no false alarm. On the FPGA: 4 of 4 faults planted in a separate device ([hunt/](hunt/README.md)) |
| **An unknown wire** | told only the first byte of a frame, it finds the coding and the speed, hears the commands, speaks them to a good and a bad device and cuts the bug down. 400 of 400 randomly invented codings worked out ([hunt/](hunt/README.md#a-wire-nobody-described)). The search for the coding runs in the SDK, the rest on the chip |
| **Good unit against bad unit** | connect one that works and one that does not (SPI or UART): it finds the shortest sequence they answer differently. 11 of 11 planted faults found and cut down ([hunt/](hunt/README.md#a-good-unit-and-a-bad-one)) |
| I2C EEPROM, 256 bytes | an outside host writes and reads it at 400 kHz, and the data stays. On the FPGA a Pico 2 did it: 200 of 200 rounds at 100 and at 400 kHz |
| SPI flash | answers "read ID" and "read data" from its own memory, clock up to 1.25 MHz |
| Receiver for an unknown speed | measures the bit rate of the signal, sets it, then receives; 3 speeds tried. On the FPGA, through a jumper: 4 of 4 speeds |
| Sensor logger | one engine reads an I2C sensor on a timer, another prints the value on a UART |
| UART-to-UART bridge | bytes go from one engine to the other inside the chip |

In the first two, Linux itself is the other end of the wire: `ping`, `lsusb` and the kernel's own drivers
talk to the chip's Verilog, on GitHub, at every change ([how, and what is simulated](linux/README.md)).
Each of them runs on **one** of the three engines, program and data together in its 1 KB:

```
usb 1-1: new low-speed USB device number 2 using vhci_hcd
usb 1-1: Product: Tessera
hid-generic 0003:1209:0001.0002: input,hidraw0: USB HID v1.11 Mouse [Tessera]

64 bytes from 192.168.77.66: icmp_seq=1 ttl=64 time=8.73 ms
```

A computer loads the programs once after power-up. Details: [instruction set](docs/isa.md).

## What it can do

Each protocol below was tested against a separate checker that we wrote from the protocol's own
specification, not from Tessera's code. "Simulation" means the Python model and the Verilog design
were both tested. "Gate level" means the same tests passed on the final chip netlist, after layout.

Protocols marked ⭐ were added **after the chip design was finished**, as programs only, with no change
to the chip. The eight marked "random" were **picked by a public random number**, not by us ([how](blind/README.md)).

| Protocol | What it is used for | What we tested | Tested in |
|---|---|---|---|
| UART | serial ports, debug consoles | send at 3 Mbaud, 1 Mbaud and 115,200 baud; receive | simulation, gate level; also on the FPGA: with a CP2102 USB-serial adapter, both ways up to 921,600 baud ([15 of 15 checks](fpga/vaaman/parts/reports/2026-12-31-60mhz-uart/uart_report.md)), and 3 Mbaud on a logic analyzer |
| SPI host | flash memory, sensors, displays | all 4 modes at 3.75 MHz, sending and receiving at once | simulation, gate level; also on the FPGA: sending in all 4 modes at 3.75 MHz, read back from a logic-analyzer capture, and both ways with our own SPI device [through jumpers](fpga/vaaman/parts/reports/2027-01-01-60mhz-spi/spi_report.md) at up to 2.5 MHz |
| SPI device ⭐ | the chip acting as the sensor | all 4 modes, answering an outside host | simulation, gate level; also on the FPGA: all 4 modes, answering our own SPI host [through jumpers](fpga/vaaman/parts/reports/2027-01-01-60mhz-spi/spi_report.md) at up to 2.5 MHz |
| I2C | sensors, EEPROMs | writing to a device at 100 and 400 kHz | simulation, gate level; also on the FPGA: with a Pico 2's own I2C block at 100 and 400 kHz, [200 of 200 write-and-read-back rounds](fpga/vaaman/parts/reports/2026-12-22-60mhz-i2c/i2c_report.md) at each speed |
| I2C, full transactions ⭐ | reading sensor registers | reads with repeated start, no reply from a device, a device that holds the clock low to slow things down | simulation, gate level |
| JTAG ⭐ | chip testing and debugging | read a chip ID, read/write a register, bypass | simulation, gate level |
| SWD ⭐ | debugging ARM microcontrollers | connect, read the debug ID, read/write a register, error reply | simulation, gate level |
| PS/2 ⭐ | keyboards and mice | acting as a keyboard, and as a computer that sends commands to a keyboard | simulation, gate level |
| CAN ⭐ | cars and industrial machines | 500 kbit/s frames with checksum and acknowledge; two senders at once, the higher-priority one wins | simulation, gate level; also on the FPGA: through two real CAN transceivers, up to 1 Mbit/s, both nodes being our own engines ([22 of 22 checks](fpga/vaaman/parts/reports/2026-12-21-60mhz-can/can_report.md)) |
| USB ⭐ | USB devices (signal level, no USB transceiver on chip) | low and full speed packets, sending and receiving whole packets (up to 64 data bytes) | simulation, gate level; also on the FPGA: low-speed packets out, read back from a logic-analyzer capture |
| 10BASE-T Ethernet ⭐ | wired networking (needs an external transformer) | sending frames with checksum and link pulses; receiving frames and checking the checksum; whole frames up to 1,518 bytes over the 4-lane link (first 64 bytes on one lane) | simulation, gate level; also on the FPGA, both ways with a real network port, 12,000 of 12,000 frames each way at once (received frames: first 64 bytes, length and checksum of each frame) |
| WS2812 ⭐ | addressable RGB LED strips | 4 LEDs, every pulse width inside the datasheet limits | simulation, gate level; also on the FPGA: read back from a logic-analyzer capture |
| DMX512 ⭐ | stage lighting | full packets, received by a second engine | simulation, gate level; also on the FPGA: sending on a logic analyzer, and receiving our own sender [through a jumper](fpga/vaaman/parts/reports/2026-12-31-60mhz-loopback/loopback_report.md), 50 of 50 packets |
| 1-Wire ⭐ | temperature sensors like the DS18B20 | reset, read the sensor's ID, read its memory, checksum on chip | simulation, gate level |
| DALI ⭐ | building lighting control | commands to a lamp and its replies | simulation (full speed), gate level (sped up 20×) |
| NEC infrared ⭐ | TV remotes | the 38 kHz carrier and the command code, sending and receiving | simulation (full speed), gate level (sped up 20×); also on the FPGA, full speed: sending on a logic analyzer, and receiving our own sender [through a jumper](fpga/vaaman/parts/reports/2026-12-31-60mhz-loopback/loopback_report.md), 20 of 20 frames |
| MIDI ⭐ | musical instruments | messages out to a synth model and in from a keyboard model, with running status | simulation, gate level; also on the FPGA, read back from a logic-analyzer capture by an independent model (31 Dec 2026): two notes at 31,250 baud, the second on running status; 200 of 200 messages received from our own sender [through a jumper](fpga/vaaman/parts/reports/2026-12-31-60mhz-loopback/loopback_report.md) |
| LIN ⭐ | car body electronics | master frames with a 13-bit break; a slave model takes one frame and answers another | simulation, gate level; also on the FPGA, read back from a logic-analyzer capture by an independent model (31 Dec 2026): a frame on the wire, break measured at 13.00 bit times |
| Modbus RTU ⭐ | industrial equipment (RS-485) | read and write registers of a server model; CRC-16 made and checked on chip, 3.5-character gaps | simulation, gate level; also on the FPGA, read back from a logic-analyzer capture by an independent model (31 Dec 2026): a request on the wire, its CRC-16 accepted by a server model |
| SMBus ⭐ | battery and power chips | Read Word and Write Byte with error checking (PEC) from the chip's CRC unit | simulation, gate level |
| I2S ⭐ | digital audio | stereo frames, 32 bits per channel, to a DAC model; every clock edge on an exact grid | simulation, gate level; also on the FPGA, read back from a logic-analyzer capture by an independent model (31 Dec 2026): three stereo frames into a DAC model, 29,297 frames per second |
| MDIO ⭐ | Ethernet PHY registers | read and write a PHY model's registers on one open-drain pin | simulation, gate level; also on the FPGA: a write, read back from a logic-analyzer capture; no PHY connected |
| Wiegand ⭐ | door card readers | a 26-bit card code with both parity bits, 50 µs pulses | simulation, gate level; also on the FPGA, read back from a logic-analyzer capture by an independent model (31 Dec 2026): 26 pulses, both parity bits right, read by a controller model |
| DHT22 ⭐ | temperature and humidity sensors | a full reading from a sensor model, checksum checked | simulation, gate level |
| S/PDIF ⭐ random | digital audio | plays stereo samples from its own memory | Verilog, read by sigrok |
| Renesas AUD ⭐ random | debug trace of car and industrial controllers | branch addresses, clock never pausing | Verilog, read by sigrok |
| Morse ⭐ random | radio | text at any speed, every pulse within 0.1 % | Verilog, read by sigrok |
| AC'97 ⭐ random | PC sound chips | registers and two audio channels, following the codec's own 12.288 MHz clock | Verilog, read by sigrok |
| Microwire ⭐ random | small EEPROMs | write, busy check, read back | Verilog, read by sigrok |
| USB Power Delivery ⭐ random | USB-C chargers | both ways in one processor: agrees on 9 V with a charger, answers each message in 27 µs (195 allowed), repeats what is not acknowledged | Verilog, read by sigrok |
| Commodore IEC ⭐ random | C64 disk drives | a command to one of two drives, with all handshakes | Verilog, read by sigrok |
| HDMI-CEC ⭐ random | TVs and players | acknowledged, broadcast and unanswered messages | Verilog, read by sigrok |
| Naming an unknown line code ⭐ | reverse engineering a signal nobody documented | one engine stamps every edge; the SDK works out the chip time, the 16-bit table and the bits; the table is loaded the next frame is received (FM0 and Miller) | simulation, gate level; also on the FPGA: ten codes from our own sender named and then received [through a jumper](fpga/vaaman/parts/reports/2026-12-31-60mhz-loopback/loopback_report.md), 10 of 10 |
| A brand-new line coding ⭐ | showing that the chip can learn new formats | a coding defined inside the test itself, sent by one engine and received by another | simulation, gate level; also on the FPGA: sent, and read back from a logic-analyzer capture |
| Line codes from the atlas ⭐ | FM0 (RFID tag replies), Miller / MFM (floppy disks), biphase-mark (S/PDIF), differential Manchester, pulse width, and two codings with no name | 10 codes sent by one engine and received by another; only the table changes | simulation, gate level; six of them also on the FPGA at 7.5 Mchip/s, each capture checked chip by chip against the code's own definition (31 Dec 2026) |
| Three protocols at once | real systems | UART, SPI and a UART receiver on three engines together | simulation, gate level; also on the FPGA: UART, SPI and WS2812 sent together |

DALI and NEC run 20 times faster in the Verilog tests only to keep the test time short; the programs
are the same. More detail on every row: [protocols.md](docs/protocols.md).

**How to check the ⭐ claim yourself.** The chip design was finished at commit `a9c56e8` (17 Dec).
The commits that added the ⭐ protocols (`84d0d69`, `ce72130`, `0c990ba`, `4d7016e`) change no file in
`src/`: run `git diff --stat <commit>^ <commit> -- src` and it prints nothing. For the eight random ones the chip is the one
whose layout was already finished: `git diff --stat bd39b2a HEAD -- src` prints nothing. The chip design has changed
since then for speed, for the computer connection and for buffers, never to add a protocol
([list](docs/decisions.md)).

**Switching protocols needs no reset.** One test loads a processor three times in a row (SPI, then
UART, then SPI in another mode, on the same pins) while the other two keep sending and receiving
without a glitch.

### What the signals look like

Captured from the Verilog simulation and decoded by the independent checkers. One clock tick is 16.7 ns.

![UART, SPI and I2C](docs/images/protocols.png)

The same 16 bits sent with six different table settings:

![Line codings](docs/images/line_codes.png)

![CAN arbitration](docs/images/can_arbitration.png)

![CAN frame, USB packet, SWD read, I2C clock stretching](docs/images/more_protocols.png)

## How we know it works

| Check | What it means | Result |
|---|---|---|
| Reference model | A Python model of the chip is compared with the Verilog design on every clock tick. | 200 programs (199 random), with 237 program words rewritten while running: no differences |
| Verilog tests | Every feature and the 22 protocols we chose, run on the Verilog design. | 66 of 66 pass |
| Random-protocol test | A public random number picked 8 protocols from a list of 29. We wrote them as programs, and sigrok, an outside logic-analyzer tool, had to read them back. | 8 of 8 pass; 8 of 8 broken versions refused ([blind/](blind/README.md)) |
| Linux tests | A real Linux kernel as the other end: its network stack pings the Verilog, its USB and mouse drivers enumerate it. | both pass ([linux/](linux/README.md)) |
| Line Code Atlas | Every wire format the line coder's table can describe, run through the Verilog coder and decoder and compared with a separate rule-based predictor. | 139,808 formats, 15,099,264 runs, 0 differences; 96,230 formats carry any data ([atlas](docs/line-code-atlas.md)) |
| FPGA tests | The same design on a board at 60 MHz, with real parts and a real network port on its pins. | 30 minutes at full load with 0 errors; 1,400 of 1,400 pings; 27 of 27 recorded demos ([all results](#hardware-status)) |
| Gate-level tests | The same tests on the final chip netlist from the layout, with the real cell models. | 65 of 65 pass on the current layout (22 Dec, commit `bd39b2a`), including the test that reloads one processor while the other two keep running. The reference-model comparison needs internal signals, so it runs only on the Verilog |
| Formal proofs | A tool checks every possible input, not just test cases: FIFOs, checksum unit, line coder and decoder. | 5 of 5 proved. A sixth check covers every table at once: what the coder sends, the decoder gives back (first 8 bits of any message) |
| Final netlist = Verilog | A proof, for every state and input, that the netlist of the finished layout does the same as the Verilog. | proved: 4,564 points; 100 of 100 netlists with one changed gate or swapped wires are refused ([how](formal/netlist/README.md)) |
| SDK tests | The Python software (assembler, drivers, models, command line, the README's own examples). | 294 pass (the built package was last checked at 156, on Python 3.11, 3.12 and 3.13) |
| Layout checks | Design rules, layout vs. circuit, antenna rules, Tiny Tapeout's final check. | all pass, 0 errors |
| Power supply drop | How much the supply voltage sags across the chip. | 0.31 mV at most (about 0.03 %) |

Run all of it with `./check_all.sh` ([last full run](docs/reports/check-all-2026-12-20.md)). What the tests found along the way, and what is still not tested: [verification.md](docs/verification.md).

## The chip layout

![Routed layout](docs/images/layout.jpg)

The final layout from the build server. The three green blocks along the bottom are the program
memories, one per engine. Everything above them is the logic, wired on five metal layers.

![Placement by block](docs/images/floorplan.png)

Every logic cell, coloured by what it belongs to. Each engine sits in its own area. The line coders and
checksum units, which make the chip programmable at every layer, take about 10 % of the logic.

Reaching 60 MHz at the worst case took several rounds of changes; each step and its measured result is in
[decisions.md](docs/decisions.md).

![Timing closure](docs/images/timing_closure.png)

## Hardware status

```
Computer ──USB── Raspberry Pi Pico 2 ──SPI── Vaaman FPGA board (runs the chip design) ── protocol pins
```

The real chip will be made later. Until then we run the same design on an FPGA board, at the chip's own 60 MHz.

![The bench on 31 December 2026](docs/images/bench/ethernet-31dec.jpg)

*The bench on 31 December 2026, the day a computer first pinged the chip on the board. Top: the Vaaman FPGA board running the
chip design. The grey cable goes from its own computer's network port to the jack at the bottom left, which is wired to the
chip's pins through a few resistors and a capacitor. Red: the MAX3485 module that turns the incoming signal into a logic level. Beside
it, the Pico 2 that links the chip to the PC. Right: the logic analyzer.*

| What ran on the board | Result |
|---|---|
| A computer pings the chip, which answers by itself | [1,400 of 1,400 pings](fpga/vaaman/parts/reports/2026-12-31-60mhz-ethernet/eth_ping_report.md), also ARP and UDP echo |
| Ethernet with a real network port, sending and receiving at once | [12,000 of 12,000 frames each way](fpga/vaaman/parts/reports/2026-12-31-60mhz-ethernet/eth_recv_report.md); 20 of 20 frames with a wrong checksum [refused](fpga/vaaman/parts/reports/2026-12-31-60mhz-ethernet/eth_send_report.md) |
| All three engines at full load for 30 minutes | [0 errors](fpga/vaaman/bringup/reports/2027-01-01-60mhz-fullload.md) in 18 billion bits per engine, sent out on a pin and read back |
| One engine reprogrammed 54,324 times in 30 minutes, all three passing data | [0 errors](fpga/vaaman/bringup/reports/2026-12-31-60mhz-stress.md) in 1,738,292 words |
| 27 protocol demos recorded with a [logic analyzer](fpga/vaaman/capture/README.md) and decoded | 27 of 27: [13](fpga/vaaman/capture/reports/2026-12-21-60mhz/capture_report.md), [I2C](fpga/vaaman/parts/reports/2026-12-22-60mhz-i2c/capture_report.md) and [13 more](fpga/vaaman/capture/reports/2026-12-31-60mhz-more/capture_report.md). In one of them an engine is reprogrammed four times while the other two keep transmitting |
| UART with a CP2102 USB-serial adapter | [15 of 15 checks](fpga/vaaman/parts/reports/2026-12-31-60mhz-uart/uart_report.md), up to 921,600 baud |
| CAN through two SN65HVD230 transceivers | [22 of 22 checks](fpga/vaaman/parts/reports/2026-12-21-60mhz-can/can_report.md), up to 1 Mbit/s |
| I2C with a Pico 2, as controller and as memory | [200 of 200 rounds](fpga/vaaman/parts/reports/2026-12-22-60mhz-i2c/i2c_report.md) each way, at 100 and 400 kHz |
| Bug hunt in a separate device (a Pico 2 playing a faulty memory) | [4 of 4 planted faults found](fpga/vaaman/parts/reports/2026-12-22-60mhz-i2c/hunt_pico_report.md), no false alarm |
| Receiving through one jumper, from our own sender: DMX512, infrared, MIDI, unknown bit rates, ten line codes | [17 of 17 checks](fpga/vaaman/parts/reports/2026-12-31-60mhz-loopback/loopback_report.md) |
| SPI both ways through jumpers, all 4 modes, host and device both ours | [9 of 9 checks](fpga/vaaman/parts/reports/2027-01-01-60mhz-spi/spi_report.md) |

The first 13 demos ran on an earlier build of the design and all passed again on the current one ([seven](fpga/vaaman/capture/reports/2026-12-31-60mhz-rerun/capture_report.md),
[six](fpga/vaaman/capture/reports/2027-01-01-60mhz-rerun/capture_report.md)). The CAN test has only run on the earlier build.

**Not run on the board yet:** the four-lane host link, the USB mouse on a real computer, comparing a good unit with a bad one,
the unknown wire, and the eight random protocols. One long stress run ended after 16 minutes with the chip
reset; the cause is not known, and it has not happened again. The full list: [to-test.md](docs/to-test.md).

| | | |
|---|---|---|
| ![UART test setup](docs/images/bench/uart-analyzer-21dec.jpg) | ![Ethernet sender](docs/images/bench/ethernet-send-23dec.jpg) | ![Parts used](docs/images/bench/parts.jpg) |
| 21 Dec: first day on the board. CP2102 adapter in the USB hub, logic analyzer, and the Pico 2 at the bottom | 23 Dec: sending Ethernet takes a network jack, two resistors and a capacitor | The outside parts: MAX3485 and CAN transceiver modules (top), network jack and CP2102 (bottom) |

To repeat it: [FPGA build](fpga/vaaman/README.md), [Pico 2 bridge](host/pico2-bridge/README.md),
[bring-up script](fpga/vaaman/README.md#bring-up-in-order), [tests with real parts](fpga/vaaman/parts/README.md).
Dated hardware reports are in [`bringup/reports/`](fpga/vaaman/bringup/reports),
[`capture/reports/`](fpga/vaaman/capture/reports) and [`parts/reports/`](fpga/vaaman/parts/reports).

## Try it

You need Python 3.9 or newer. Everything below runs on a simulated chip.

```sh
pip install -e sdk                      # assembler, chip model, drivers
tessera demo uart --text hello          # send "hello" over UART
tessera demo spi --mode 3               # an SPI transfer in mode 3
python sdk/examples/new_line_code.py    # make up a new line coding and use it
```

Light three LEDs from Python:

```python
from tessera import Tessera
from tessera.protocols import Ws2812
from tessera.regs import uo

dev = Tessera()            # simulated chip; use Tessera.serial("/dev/ttyACM0") for the board
Ws2812(dev, eng=0, pin=uo(1)).show([(255, 0, 0), (0, 255, 0), (0, 0, 255)])
```

Run the Verilog tests (needs Icarus Verilog 12 or newer):

```sh
pip install -r test/requirements.txt
cd test && make
```

## Where to find what the competition asks for

| Required | Where |
|---|---|
| Chip design (Verilog) | [`src/`](src/) |
| Tests | [`test/`](test/), [`sdk/tests/`](sdk/tests/), [`formal/`](formal/), [`fpga/vaaman/sim`](fpga/vaaman/sim) |
| Passing layout and precheck | the `gds` build on GitHub Actions ([info.yaml](info.yaml), [src/config.json](src/config.json)) |
| Architecture and instruction set | [architecture.md](docs/architecture.md), [isa.md](docs/isa.md) |
| Assembler and example programs | [`sdk/`](sdk/), [programs](sdk/tessera/programs/), [examples](sdk/examples/) |
| Write-up | **[writeup.md](docs/writeup.md)**, [verification.md](docs/verification.md), [random-protocol test](blind/README.md) |
| How AI tools were used | [ai-use.md](docs/ai-use.md), [CLAUDE.md](CLAUDE.md) |
| Datasheet | [info.md](docs/info.md) |

## Folders

| Folder | Contents |
|---|---|
| `src/` | the chip design |
| `linux/` | a real Linux kernel pings the Verilog and enumerates it as a USB mouse |
| `blind/` | eight protocols picked at random: rules, draw, results, and the SDK running on the Verilog |
| `hunt/` | the chip finds bugs in other devices by itself and shrinks them |
| `test/` | Verilog tests; `test/sram_model/` holds IHP's memory models, unchanged |
| `sdk/` | Python tools: assembler, chip model, drivers, checkers, protocol programs |
| `formal/` | formal proofs |
| `fpga/vaaman/` | the FPGA version of the chip, its tests and the hardware test scripts |
| `host/` | firmware for the Pico 2 bridge |
| `flow/` | extra layout analysis (power supply drop) |
| `docs/` | write-up, architecture, decisions, figures and reports |
| `librelane_plugin_*.py`, `odb_*.py` | extra steps for the layout build: memory power wiring and a small via fix |

## Credits

Built on Tiny Tapeout's [IHP Verilog template](https://github.com/TinyTapeout/ttihp-verilog-template)
and [CMOS5L SRAM example](https://github.com/TinyTapeout/ttihp-cmos5l-sram-example) (whose memory power
step comes from Ken Pettit's PRISM design). FPGA pin names and clock settings come from Vicharak's
Vaaman documentation. The explainer page embeds three.js (MIT). Licence: Apache-2.0.
