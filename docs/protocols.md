# Protocols, and how each one was added

Evidence levels: `model` (Python reference model), `RTL` (the Verilog in simulation), `GL` (the netlist of the finished
layout), `FPGA` (on the board). The short version is in the [write-up](writeup.md); settings per protocol are in the
[README](../README.md#what-it-can-do).

## What was shown

| Protocol | What is checked | Evidence |
|---|---|---|
| UART 8N1 TX and RX | 3 Mbaud, 1 Mbaud, 115200; every TX edge on the exact bit grid | model, RTL, GL |
| SPI host, modes 0-3 | full duplex at 3.75 MHz SCK | model, RTL, GL |
| SPI target, modes 0-3 | the chip is the device for an outside host | model, RTL, GL |
| I2C host | 100 and 400 kHz; register write, read with repeated START, NACK, clock stretching | model, RTL, GL, FPGA |
| JTAG host | IDCODE, IR/DR scans, BYPASS, against a 16-state TAP model | model, RTL, GL |
| SWD host | line reset, JTAG-to-SWD, DPIDR, CTRL/STAT, FAULT; no contention at turnarounds | model, RTL, GL |
| PS/2 device and host at once | keyboard emulation; host sends commands (set LEDs, read ID) | model, RTL, GL |
| CAN 2.0A | 500 kbit/s frames with CRC-15, stuffing, ACK both ways; arbitration inside full frames | model, RTL, GL |
| USB low and full speed | tokens, data, handshakes, EOP; send and receive (whole packets up to 64 data bytes) | model, RTL, GL |
| 10BASE-T | frames with FCS, TP_IDL and link pulses; receive with FCS checked on chip: whole frames up to 1,518 bytes over the quad host link, the first 64 bytes on one lane | model, RTL, GL; also FPGA with a real network port: sending 200 of 200 right, receiving on one lane 48,949 of 49,000 ([report](../fpga/vaaman/parts/reports/2026-12-23-60mhz-ethernet/eth_recv_report.md)) |
| WS2812, DMX512, 1-Wire | LED chain, BREAK/MAB/slots, reset/presence/ROM with CRC-8/MAXIM on chip | model, RTL, GL |
| DALI, NEC infrared | Manchester both ways at 1200 bit/s; 38 kHz carrier made by the engine | model (full scale), RTL and GL (1/20 time scale) |
| MIDI, LIN, Modbus RTU | 31,250 baud messages both ways; LIN master with a 13-bit break, a slave model answering; Modbus requests with CRC-16 made and checked by the CRC unit and 3.5-character gaps kept by the engine | model, RTL, GL; all three also FPGA, from a logic-analyzer capture decoded by the same independent models ([report](../fpga/vaaman/capture/reports/2026-12-31-60mhz-more/capture_report.md)) |
| SMBus, MDIO | Read Word / Write Byte with PEC from the CRC unit; clause 22 reads and writes on one open-drain pin | model, RTL, GL |
| I2S, Wiegand, DHT22 | stereo 32-bit frames with every BCLK edge on a 10-clock grid; a 26-bit card code; a sensor reading told apart by pulse length | model (Wiegand and DHT22 scaled), RTL (real timing), GL (Wiegand divided by 10); I2S and Wiegand also FPGA at full scale ([report](../fpga/vaaman/capture/reports/2026-12-31-60mhz-more/capture_report.md)) |
| CRC catalogue | CRC-32, CRC-16/IBM-3740, CRC-15/CAN, CRC-5/USB, CRC-16/USB, CRC-8 | model, RTL, GL (CRC-16/USB and CRC-8/SMBUS: model) |
| Line codings | NRZ, NRZI, Manchester, differential Manchester, biphase mark, Miller; decode with ±0.5 % clock error | model, RTL, GL |
| Concurrency | UART TX + SPI host + UART RX on three engines at once | model, RTL, GL |
| Devices from on-chip memory (ISA v1) | a 256-byte I2C EEPROM at 400 kHz and an SPI flash (0x9F, 0x03) at up to 1.25 MHz answering outside hosts, host link silent | model, RTL, GL; the I2C memory also FPGA, against a Pico 2 |
| USB low-speed device (ISA v1) | one engine answers enumeration, control requests and interrupt polls from its memory: data toggles, retries after damaged packets, STALL, bus reset, host clock ±1.5 %, answers 2.2 bit times after the host | model, RTL, GL; **a Linux kernel enumerates the Verilog as a mouse** |
| Bug hunter (ISA v1) | two engines find a fault in an I2C memory with random traffic and shrink it to the fewest steps, no host; then the case repeats with a scope trigger. 98 of 111 broken memories caught, no false alarm, misses listed ([hunt/](../hunt/README.md)) | model, RTL, FPGA (4 of 4 faults in a Pico 2) |
| A wire nobody described (ISA v1) | told only the first byte of a frame: finds the coding and speed (SDK on the host, from edges stamped on chip), hears the commands, speaks them to a good and a faulty device, cuts the bug down alone. 400 of 400 randomly invented codings; 12 of 12 faults | RTL |
| Good unit against bad unit (ISA v1) | three engines in a ring: a 112-word brain that knows no protocol, hands for SPI or UART on both units; finds the shortest sequence they answer differently. 11 of 11 planted faults, no false alarm; also against a model when there is no good unit | RTL |
| S/PDIF, AUD, Morse, AC'97, Microwire, USB Power Delivery, Commodore IEC, HDMI-CEC | the random draw; AC'97 follows an outside 12.288 MHz clock at 4.88 clocks per bit with 17 ns set-up and 33 ns hold | RTL, read by sigrok |
| USB Power Delivery port | one engine receives, checks, acknowledges in 27 us, sends and repeats; agrees on 9 V with an outside charger model whose bit rate is up to 20 % off | RTL, read by sigrok |
| 10BASE-T IP station (ISA v1) | one engine answers ARP, ping and UDP echo from its memory, FCS checked and made on chip, link pulses; frames up to 296 bytes | model, RTL, GL; **Linux pings the Verilog** |
| Standalone systems (ISA v1) | an I2C sensor logger printing on a UART; a UART-to-UART bridge over an engine link; a receiver that measures the bit rate and sets its own coder | model, RTL, GL |

USB and 10BASE-T are logic level: the board needs a transceiver or magnetics.

## Adding a protocol after the design was finished

WS2812 ("NeoPixel") LEDs were added on 18 Dec, after the engines' Verilog was finished. A WS2812 bit is
a pulse whose *width* encodes the value: 0.4 µs high for a 0, 0.8 µs high for a 1, in a 1.2 µs slot.
That is a line coding, so the whole hardware part is **one table entry** (`sdk/tessera/regs.py`):

```python
# 3 chips per bit: 0 = 100 (short high), 1 = 110 (long high); 400 ns chips
"ws2812": (line_table({(p, b): ([1, 1, 0] if b else [1, 0, 0]) for p in (0, 1) for b in (0, 1)}), 3, 0),
```

and the framing is a 10-instruction program (`sdk/tessera/programs/ws2812/tx.tas`):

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

## Reprogrammability, in evidence

- **New line coding = a new 16-bit table.** Six standard codings run one program (`line/stream.tas`);
  WS2812 is a seventh table entry; a test defines a coding nobody put in the chip and sends and receives it.
- **Every table, not a sample.** The table is 16 bits, so all of it can be checked. The
  [Line Code Atlas](line-code-atlas.md) lists the 139,808 distinct codings (1 to 4 chips per bit, two
  modes), runs each through the Verilog coder and decoder (15,099,264 runs) and compares every run with
  four rules coded separately from the Verilog: 0 differences. 96,230 codings carry any
  data. The script finds FM0, Miller/MFM, biphase-mark, differential Manchester and both Manchester
  conventions by searching for their waveforms; it also reports what a table cannot do (CMI, three-level
  and block codes). Ten of the codes run engine to engine through the pins with the same two programs
  (`test/test_atlas.py`), and a bounded formal check covers every decodable table at once (the full sweep is RTL, the ten codes also
  gate level; nothing of it on the FPGA).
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
  | 18 Dec | WS2812 LEDs | one table entry and a 10-instruction program |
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
