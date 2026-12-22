# Tessera: every layer of a wire protocol, programmable

*Write-up for the Jane Street × Tiny Tapeout protocol emulator ASIC competition.
Every claim carries its evidence level: `model` (Python golden model), `RTL` (cocotb on the Verilog),
`formal` (SymbiYosys), `GL` (gate level on CI's routed netlist), `FPGA`, `silicon`. Numbers come from this
repo's tests and CI runs; nothing is claimed beyond its level.*

| | |
|---|---|
| What | 3 protocol engines, a table-driven line coder **and** decoder, a parameterised CRC unit and absolute-time I/O, on 8 × 4 tiles of IHP SG13CMOS5L |
| Protocols | 30 protocols, from UART to USB, CAN, 10BASE-T, AC'97, USB Power Delivery and HDMI-CEC, all firmware; 27 of them (plus SPI as a device and full I2C transactions) added after the engines' Verilog was finished, with no RTL change |
| Evidence | 22 protocols at `GL`; 8 picked by a public random draw at `RTL`, judged by sigrok; golden model checked against the RTL clock by clock; formal proofs on the FIFO, CRC, coder and decoder; the design runs at 60 MHz on an FPGA: 10BASE-T into a real network port, I2C both ways and the bug hunter against a separate device; the version before it (ISA v0) passed 13 protocol demos there |
| Physical | 60 MHz at every corner (62.5 MHz at 1.08 V, 125 °C), 0 DRC, LVS clean, precheck passes, 0.31 mV static IR drop |

## 1. The idea

Programmable I/O blocks such as the RP2040/RP2350 PIO make **timing and framing** programmable:
small state machines (four per PIO block, sharing 32 instructions of program memory, with 4-word
FIFOs; RP2350 datasheet, chapter 11) toggle pins on an exact clock. What a bit *looks like* on the
wire and whether a frame is *intact* stay in software. Tessera puts all four layers of a wire
protocol in programmable hardware:

| Layer | Question | Tessera mechanism |
|---|---|---|
| Timing | when does a bit move? | `waitt`: stall until the shared timebase passes T, then T += step; the next edge lands on an exact clock grid whatever path the code took |
| Line coding | what does a bit look like? | a line coder **and** decoder driven by one 16-bit table: each bit becomes 1-4 chips chosen by {previous bit, bit}; bit stuffing after N ones or N equal bits |
| Integrity | is the frame intact? | a CRC unit with any width 1-32, polynomial, init, reflection and xor-out, fed by firmware or tapped from the coder/decoder (data bits only, never stuff bits) |
| Framing | what do the bits mean? | firmware on small engines: one 32-bit instruction per clock, jumps 2, never data-dependent |

**A protocol the chip was never designed for is a program plus table values, not new silicon.** And
because the decoder reads the same table as the coder, anything Tessera can send it can also receive.

## 2. Architecture

![Block diagram](images/architecture.png)

Three engines (a parameter) share 24 pins, a 32-bit timebase and 8 event lines. Each engine has a
256 × 32 IHP SRAM for its program, X/Y/ISR/OSR/T registers, side-set and delay, a 2-word TX FIFO and an RX FIFO (16 words on engine 0, 4 on engines 1 and 2),
a line coder, a line decoder with clock recovery and a CRC unit. A host (a Raspberry Pi Pico 2 on the
demo board) loads programs and moves data over SPI. The host link (v2) returns a status byte with every
engine's FIFO flags in each 40-bit frame and performs the frame's push or pop only if that byte allowed
it, so the host's view and the chip's action cannot race: ~344 clocks per FIFO word at SCK = clk/8.

Block by block, with area: [architecture.md](architecture.md). Instruction set and registers: [isa.md](isa.md).

## 3. Worked example: adding a protocol after tape-out

WS2812 ("NeoPixel") LEDs were added on 18 Dec, after the engines' Verilog was finished. A WS2812 bit is
a pulse whose *width* encodes the value: 0.4 µs high for a 0, 0.8 µs high for a 1, in a 1.2 µs slot.
That is a line coding, so the whole hardware part is **one table entry** (`sdk/tessera/regs.py`):

```python
# 3 chips per bit: 0 = 100 (short high), 1 = 110 (long high); 400 ns chips
"ws2812": (line_table({(p, b): ([1, 1, 0] if b else [1, 0, 0]) for p in (0, 1) for b in (0, 1)}), 3, 0),
```

and the framing is a 9-instruction program (`sdk/tessera/programs/ws2812/tx.tas`):

```
top:    pull block
        out line, 24            ; coder still off: fills its buffer
        lc on
next:   jmp pin, drain          ; nothing queued: finish the burst
        pull block
        out line, 24
        jmp next
drain:  wait 1 lcidle
        lc off
        jmp top
```

It is checked by a WS2812B model written from the datasheet (every high and low time against the
±150 ns windows, latch after 50 µs low), never by Tessera's own table, at `model`, `RTL` and `GL`.
Adding it took one commit with no file in `src/` (`4d7016e`). The same route gave DMX512, 1-Wire, DALI
and NEC infrared the same day.

The tests go one step further: `test/test_bus.py` defines a coding nobody put in the chip (inverted
Manchester, G. E. Thomas convention) **inside the test**, as a 16-bit value, sends with it on one
engine and receives with it on another (`GL`).

## 4. Protocols demonstrated

| Protocol | What is checked | Evidence |
|---|---|---|
| UART 8N1 TX and RX | 3 Mbaud, 1 Mbaud, 115200; every TX edge on the exact bit grid | model, RTL, GL |
| SPI host, modes 0-3 | full duplex at 3.75 MHz SCK | model, RTL, GL |
| SPI target, modes 0-3 | the chip is the device for an outside host | model, RTL, GL |
| I2C host | 100 and 400 kHz; register write, read with repeated START, NACK, clock stretching | model, RTL, GL |
| JTAG host | IDCODE, IR/DR scans, BYPASS, against a 16-state TAP model | model, RTL, GL |
| SWD host | line reset, JTAG-to-SWD, DPIDR, CTRL/STAT, FAULT; no contention at turnarounds | model, RTL, GL |
| PS/2 device and host at once | keyboard emulation; host sends commands (set LEDs, read ID) | model, RTL, GL |
| CAN 2.0A | 500 kbit/s frames with CRC-15, stuffing, ACK both ways; arbitration inside full frames | model, RTL, GL |
| USB low and full speed | tokens, data, handshakes, EOP; send and receive (whole packets up to 64 data bytes) | model, RTL, GL |
| 10BASE-T | frames with FCS, TP_IDL and link pulses; receive with FCS checked on chip: whole frames up to 1,518 bytes over the quad host link, the first 64 bytes on one lane | model, RTL, GL; sending also FPGA: 200 of 200 frames right in a real network port |
| WS2812, DMX512, 1-Wire | LED chain, BREAK/MAB/slots, reset/presence/ROM with CRC-8/MAXIM on chip | model, RTL, GL |
| DALI, NEC infrared | Manchester both ways at 1200 bit/s; 38 kHz carrier made by the engine | model (full scale), RTL and GL (1/20 time scale) |
| MIDI, LIN, Modbus RTU | 31,250 baud messages both ways; LIN master with a 13-bit break, a slave model answering; Modbus requests with CRC-16 made and checked by the CRC unit and 3.5-character gaps kept by the engine | model, RTL, GL |
| SMBus, MDIO | Read Word / Write Byte with PEC from the CRC unit; clause 22 reads and writes on one open-drain pin | model, RTL, GL |
| I2S, Wiegand, DHT22 | stereo 32-bit frames with every BCLK edge on a 10-clock grid; a 26-bit card code; a sensor reading told apart by pulse length | model (Wiegand and DHT22 scaled), RTL (real timing), GL (Wiegand divided by 10) |
| CRC catalogue | CRC-32, CRC-16/IBM-3740, CRC-15/CAN, CRC-5/USB, CRC-16/USB, CRC-8 | model, RTL, GL (CRC-16/USB and CRC-8/SMBUS: model) |
| Line codings | NRZ, NRZI, Manchester, differential Manchester, biphase mark, Miller; decode with ±0.5 % clock error | model, RTL, GL |
| Concurrency | UART TX + SPI host + UART RX on three engines at once | model, RTL, GL |
| Devices from on-chip memory (ISA v1) | a 256-byte I2C EEPROM at 400 kHz and an SPI flash (0x9F, 0x03) at up to 1.25 MHz answering outside hosts, host link silent | model, RTL |
| USB low-speed device (ISA v1) | one engine answers enumeration, control requests and interrupt polls from its memory: data toggles, retries after damaged packets, STALL, bus reset, host clock ±1.5 %, answers 2.2 bit times after the host | model, RTL; **a Linux kernel enumerates the Verilog as a mouse** |
| Bug hunter (ISA v1) | two engines find a fault in an I2C memory with random traffic and shrink it to the fewest steps, no host; then the case repeats with a scope trigger. 98 of 111 broken memories caught, no false alarm, misses listed ([hunt/](../hunt/README.md)) | model, RTL |
| A wire nobody described (ISA v1) | told only the first byte of a frame: finds the coding and speed (SDK on the host, from edges stamped on chip), hears the commands, speaks them to a good and a faulty device, cuts the bug down alone. 400 of 400 randomly invented codings; 12 of 12 faults | RTL |
| Good unit against bad unit (ISA v1) | three engines in a ring: a 112-word brain that knows no protocol, hands for SPI or UART on both units; finds the shortest sequence they answer differently. 11 of 11 planted faults, no false alarm; also against a model when there is no good unit | RTL |
| S/PDIF, AUD, Morse, AC'97, Microwire, USB Power Delivery, Commodore IEC, HDMI-CEC | the random draw; AC'97 follows an outside 12.288 MHz clock at 4.88 clocks per bit with 17 ns set-up and 33 ns hold | RTL, read by sigrok |
| USB Power Delivery port | one engine receives, checks, acknowledges in 27 us, sends and repeats; agrees on 9 V with an outside charger model whose bit rate is up to 20 % off | RTL, read by sigrok |
| 10BASE-T IP station (ISA v1) | one engine answers ARP, ping and UDP echo from its memory, FCS checked and made on chip, link pulses; frames up to 296 bytes | model, RTL; **Linux pings the Verilog** |
| Standalone systems (ISA v1) | an I2C sensor logger printing on a UART; a UART-to-UART bridge over an engine link; a receiver that measures the bit rate and sets its own coder | model, RTL |

**Memory and self-configuration (ISA v1, 22 Dec).** The first design could send and receive but not
remember: an engine's SRAM held only instructions. `ld`/`st` make the same 1 KB data memory as well, with
no extra SRAM and no new path into execute logic (a loaded word goes through the instruction register, so
the SRAM's 5.5 ns still ends in a flop). `st cfg.NAME` lets a program rewrite its own bit rate, line code,
CRC and pins; engine links carry words between engines with no host. It costs 4.0 % more synthesized cell
area after removing duplicated registers. The first
layouts missed 60 MHz at the slow corner (52.2 MHz): one instruction bit was decoded through two weak
gates on long wires. Decoding the source and destination fields one clock earlier fixed it without
changing any behaviour; section 5 has the sign-off of that layout.

Settings and details per row: [README](../README.md#protocols-and-how-we-know-they-work). USB and
10BASE-T are logic level: the board needs a transceiver or magnetics.

## 5. Physical design

![Routed layout](images/layout.jpg)

Hardened by Tiny Tapeout's GitHub action (LibreLane 3.1.0rc1). What it took, each step measured:

1. **Fit.** Timing-driven synthesis produced 1.02 mm² of cells, a third of it buffers: it does not
   fit beside the SRAMs. Area-driven synthesis (`AREA 0`) gave 0.56 mm² for four engines.
2. **Routability.** Tiles route signals on Metal1-4 only; with four engines global routing reached
   112 % on Metal3. Pin groups without wrap-around, two shared shifters instead of six (proved
   equivalent by the lockstep test), three engines, and read-back and pin buses as OR-chains
   (engine 2 → 1 → 0 → pads) brought Metal3 to 73.7 % and detailed routing to 0 violations.
3. **SRAM power.** The SRAMs are powered by Tiny Tapeout's ExtendPowerStripes step; a post-route fix
   squares off 5 nm Via1/Via2 pad notches that the router leaves and KLayout DRC rejects.
4. **60 MHz at 1.08 V, 125 °C.** The first layout ran 73 MHz typical but 45 MHz at the slow corner:
   the SRAM's 5.5 ns clock-to-output sat on every path. An instruction register (jumps cost 2 clocks,
   still data-independent), pre-decoded opcodes, per-engine pin synchronisers, a 1.2 ns transition
   limit, resizer margins and jump-condition flags written with X/Y (13 logic levels off the fetch
   path) closed it.
5. **Signal edges inside the library's range.** Timing passed, but 1,705 pins switched slower than the
   1.2 ns limit at the slow corner, so their delays were extrapolated. Repairing 40 % (slew) and 30 %
   (capacitance) below the limits, because the router's parasitic estimates are optimistic, cut that to
   740 (worst 4.2 → 3.1 ns) and raised the slow corner to 62.8 MHz for +0.6 % cell area.
6. **A deeper receive buffer without losing 60 MHz.** Sixteen-word RX FIFOs on all three engines
   took the die to 74 % and four layouts in a row failed: the reset tree (fixed with a registered
   reset), the waitt compare (now a flag written with T), the FIFO's data input fanning out to 512
   flops (now one landing register, proved invisible), then placement itself. Engine 0 keeps 16
   words, engines 1 and 2 have 4, and the layout closes at 68.8 % ([decisions](decisions.md), 20-21 Dec).

![Timing closure](images/timing_closure.png)

| Sign-off (CI, commit `bd39b2a`, run 50942193142) | Result |
|---|---|
| Setup, every corner | 62.5 MHz at 1.08 V / 125 °C (+0.66 ns), 100.1 MHz typical, 151.1 MHz fast |
| Hold | positive at every corner |
| DRC, LVS, antenna | 0, clean, 0 |
| Tiny Tapeout precheck | pass |
| Gate-level tests on the routed netlist | 65 pass, 0 fail, 1 skipped (the lockstep test needs internal signals, so it is RTL-only) |
| Static IR drop (OpenROAD PDNSim, 3 corners) | 0.31 mV worst; every VPWR and VGND shape connected ([report](reports/irdrop.md)) |
| Max transition / capacitance / fanout (slow corner) | 1,654 / 19 / 17 over the limits (ISA v0's layout had 836 / 6 / 30, the first 60 MHz layout had 1,705 / 7 / 38; see point 5) |

![Placement by block](images/floorplan.png)

**Use of the area.** Standard cells cover 0.690 mm² (69.4 % utilization) plus 0.148 mm² of SRAM. The
placer kept each engine in its own region. The blocks that make line coding and integrity programmable,
the line coders and decoders and the CRC units, are 10 % of the placed logic; the engine cores 56 %;
the FIFOs 15 %, most of it engine 0's 16-word receive buffer.
Three engines instead of four is the routing limit above, not spare area: the four-engine build did
not route on Metal1-4.

## 6. Verification

| Layer | What it does | Result |
|---|---|---|
| Golden model | cycle-accurate Python model of the engine, coder, decoder, CRC and FIFOs (`sdk/tessera/engine_model.py`), and of the whole chip (`chip_model.py`) | the spec the RTL is held to |
| Lockstep | 25 pieces of state compared with the RTL every clock: 200 programs (1 directed, 199 random), 397,881 instructions, program words rewritten under the running engine, all 62 sub-operations; a planted model bug is caught | RTL |
| Independent checkers | decoders and device models written from each protocol's specification (`tessera.decode`, `tessera.devices`): an I2C target, a JTAG TAP, an SWD target, a WS2812 chain, a DMX receiver, a DALI gear, a USB host, an Ethernet PHY... Never Tessera's own tables | model, RTL, GL |
| Linux | the Verilog in Verilator, loaded once and then alone, against a Linux kernel: `ping`, `arping` and UDP sockets through a TAP interface; the kernel's USB core and HID driver through its virtual USB port ([linux/](../linux/README.md)). The wire-side bridges are written from the standards | RTL, CI on every change |
| Formal | SymbiYosys, for all inputs: FIFO occupancy and flags; CRC unit bounds; coder and decoder buffers never overfill and keep unused bits zero; the stuffing run counter stays below N | formal |
| Final netlist | a proof that the netlist of the layout does the same as the Verilog for every state and input: 4,564 points at the flip-flops, pins and SRAMs, by induction, with the RTL's one-hot promise proven too; 100 of 100 netlists with one changed gate or swapped wires are refused ([formal/netlist](../formal/netlist/README.md)) | formal |
| Gate level | the same tests on CI's routed netlist with the PDK cell models, every push | GL |
| FPGA | the RTL on a Vicharak Vaaman (Efinix Trion T120) through the Pico 2 bridge: a bring-up script and a logic-analyzer kit that checks 13 protocol demos from sigrok captures with the same independent checkers ([fpga/vaaman](../fpga/vaaman/README.md)); both run on the chip model in CI | ISA v0 at 60 MHz: bring-up, 13 of 13 demos, a CP2102 and two CAN transceivers pass. ISA v1 at 60 MHz: 200 of 200 Ethernet frames right in a real network port, 200 of 200 I2C rounds each way with a Pico 2, bug hunter 4 of 4 faults planted in the Pico, no false alarm. The board also found what simulation had not: a slow SCL edge that reads low again, now in the model |

The flow found real bugs: an RTL bug the golden model caught that no directed test had hit, a decoder
configuration bug found by the formal proof, a host-link race found by RTL tests, and more
([verification.md](verification.md)).

## 7. Reprogrammability, in evidence

- **New line coding = a new 16-bit table.** Six standard codings run one program (`line/stream.tas`);
  WS2812 is a seventh table entry; a test defines a coding nobody put in the chip and sends and receives it.
- **Every table, not a sample.** The table is 16 bits, so all of it can be checked. The
  [Line Code Atlas](line-code-atlas.md) lists the 139,808 distinct codings (1 to 4 chips per bit, two
  modes), runs each through the Verilog coder and decoder (15,099,264 runs) and compares every run with
  four rules coded separately from the Verilog: 0 differences. 96,230 codings carry any
  data. The script finds FM0, Miller/MFM, biphase-mark, differential Manchester and both Manchester
  conventions by searching for their waveforms; it also reports what a table cannot do (CMI, three-level
  and block codes). Ten of the codes run engine to engine through the pins with the same two programs
  (`test/test_atlas.py`), and a bounded formal check covers every decodable table at once (RTL and formal;
  not yet gate level or FPGA).
- **The table also works backwards: name a code nobody told us.** One engine stamps every edge of
  an unknown signal with the clock counter (`capture/edges.tas`, 8 words). `tessera.identify` finds the
  chip time from the gaps, cuts the signal into symbols and fills in the table by a small search; a
  known preamble picks between mirror images. The table that comes out is loaded into LC_CFG and the
  chip receives the next frame in that code. Shown for FM0 and Miller/MFM on the Verilog
  (`test/test_identify.py`) and on the chip model; the identifier alone also on five codes with jitter.
  Limits: one table and K <= 4, as the coder itself; about 170,000 edges per second sustained on one
  host lane; with no known bits several tables remain.
- **New CRC = new configuration.** One program computes every catalogue CRC.
- **Receive reuses transmit.** The decoder reads the coder's table.
- **27 protocols, and full I2C transactions, after the RTL was finished.** The engines were feature-complete at commit `a9c56e8`
  (17 Dec). The commits that added protocols since (`84d0d69`, `ce72130`, `0c990ba`, `4d7016e`) touch no
  file in `src/` (`git diff --stat <commit>^ <commit> -- src` is empty). The RTL has changed since,
  for the host link, for timing and for buffers, never for a protocol: SPI v2 (`80d7abf`) and the
  quad host link; registered jump flags (`0ce5826`), a registered reset and two more flags, all the
  same behaviour clock for clock (lockstep); a deeper RX FIFO on engine 0, a flush bit and an
  overflow flag (20-21 Dec, [decisions](decisions.md)). Every program written before those changes
  still assembles and runs.

  | Added | Protocols | What it needed |
  |---|---|---|
  | 17 Dec | I2C any transaction + clock stretching, SPI target (4 modes), JTAG, SWD, PS/2 device and host, CAN 2.0A frames, USB LS/FS packets, 10BASE-T frames | programs; the SDK compiles packet programs |
  | 17 Dec | USB and 10BASE-T receive, CAN arbitration inside full frames, SPI target modes 1/3, PS/2 host commands | programs |
  | 18 Dec | WS2812 LEDs | one table entry and a 9-instruction program |
  | 18 Dec | DMX512, 1-Wire, DALI, NEC infrared | programs and configuration |
  | 21 Dec | MIDI, LIN, Modbus RTU, SMBus with PEC, I2S, MDIO, Wiegand, DHT22 | 7 short programs (5 to 35 words) and configuration; MIDI and SMBus reuse the UART and I2C programs |
  | 22 Dec | S/PDIF, AUD, Morse, AC'97, Microwire, USB Power Delivery, Commodore IEC, HDMI-CEC (picked at random) | 10 programs of 4 to 73 instructions |

- **Reprogramming while running.** `test_reprogram_one_engine_while_others_run` loads engine 1
  three times over the host link (SPI mode 0, UART, SPI mode 3 on the same pins: stop, load, flush,
  restart) with no chip reset, while engine 0 keeps sending UART with every edge on its bit grid and
  engine 2 keeps receiving. The every-clock lockstep also rewrites program words under a running
  engine (237 in the 200-program run) and matches the model. A full 256-word program is 256 host frames:
  about 1.5 ms on one lane and 0.45 ms on the quad link at 60 MHz.
- **Eight protocols we did not choose.** The pool was every wire protocol sigrok can decode that Tessera did not
  have (29). The list and the rule were public before a drand random number picked eight. All eight run on
  the unchanged Verilog, sigrok's own decoders read back what was sent, and each check refuses a version
  with one broken line: [blind/](../blind/README.md).

## 8. Toolchain

`pip install -e sdk` gives the assembler (`tessera asm`), the golden model, a host API that runs the
same code on the model, the RTL (cocotb) and the board (Pico 2 bridge), protocol drivers, packet
compilers (CAN, USB, Ethernet frames become programs) and the independent checkers. Programs:
`sdk/tessera/programs/*.tas`. Pico 2 bridge firmware: `host/pico2-bridge`.

## 9. How AI was used

Claude (claude.ai) wrote much of the code, tests and documents under the team's direction; every
change was gated by tests against independent references, the golden model, gate-level simulation and
the real layout flow, and the team reviewed it. Entry by entry: [ai-use.md](ai-use.md).

## 10. Limitations

- 3 engines, not 4 (routing on Metal1-4). Pin groups do not wrap past pin 23.
- Receiver: edge-resynchronised clock recovery (USB-style), not a filtered DPLL. After the last bit of
  a 1-chip coding (NRZ/NRZI) it decodes idle chips until end of frame (firmware frames by length or
  CRC). No hardware USB EOP detection.
- Host link: ~5.5 Mbit/s of payload over SPI v2 on one lane, ~18.5 Mbit/s on the quad link
  (VERSION 5, opt-in, borrows ui[7:5] and uo[7:5]). Engine 0's RX FIFO is 16 words (engines 1 and 2: 4), so a whole
  USB packet (up to the 64-byte maximum) streams to the host on one lane; whole 10BASE-T frames
  (up to 1,518 bytes) need the quad link, and on one lane the receiver keeps each frame's first 64
  bytes with its length and FCS check ([decisions](decisions.md), 18 and 20 Dec).
- Clock: 10BASE-T needs ±100 ppm. Tiny Tapeout measured the demo board's 60 MHz at +92 ppm, inside the
  limit with almost no margin; for Ethernet use a dedicated oscillator on the clock pin.
- The USB device program fills its engine's memory; it refuses GET_STATUS and CLEAR_FEATURE, which a certified
  device must answer (Linux does not mind). The network station is half duplex without collision detection.
  Both are logic level: a real cable needs a transceiver, or a driver and magnetics.
- Data memory shares the engine's 256 words with its program, and it is volatile: the EEPROM and flash
  programs emulate the protocol and hold data only while the chip is powered and selected.
- State is lost when the design is deselected: the host reloads programs and configuration after
  reselection (`Device.load`; three full 256-word programs are 768 SPI frames, about 4.4 ms at 7.5 MHz SCK).
- I/O timing at the pads (~10 ns round trip, ~66 MHz toggle) is Tiny Tapeout's estimate, not measured.
- Not yet: silicon. On the FPGA not yet: 10BASE-T receive, USB on a real computer, the quad host link, two units compared, the unknown wire.
