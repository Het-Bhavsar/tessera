![](../../workflows/gds/badge.svg) ![](../../workflows/test/badge.svg) ![](../../workflows/formal/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/fpga/badge.svg)

# Tessera: a programmable protocol emulator chip

Entry to Jane Street's [protocol emulator ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/),
built through Tiny Tapeout on IHP 130 nm SG13CMOS5L (8x4 tiles, 3 engines, 3 SRAMs, 60 MHz signed off at every corner).

**The idea:** every layer of a wire protocol is programmable.

| Layer | How Tessera makes it programmable |
|---|---|
| *When* bits move | absolute-time I/O: `waitt` waits for a timestamp on a shared 32-bit timebase, so edges land on an exact clock grid whatever path the code took |
| *How* bits look on the wire | a line coder/decoder driven by a **16-bit table**: NRZ, NRZI, Manchester, differential Manchester, biphase mark and Miller are just entries, and a new coding is a new table, not new silicon. Bit stuffing (USB/HDLC or CAN style) and clock recovery are built in |
| *Whether* bits are intact | a CRC of any width 1-32 with programmable polynomial, init, reflection and xor-out, fed from firmware or tapped from the line |
| *What* bits mean | firmware on three small engines (14 opcodes, 256 instructions each in SRAM), with events to synchronize them |

No UART, SPI or I2C block is hard-wired. Every protocol below is a program plus configuration.

![Block diagram](docs/images/architecture.png)

## What works, and how we know

Evidence levels: `model` (golden model) → `RTL` (cocotb on the Verilog) → `formal` → `GL` (gate level, the
post-layout netlist from CI) → `FPGA` → `silicon`. Nothing is claimed beyond its level.
Every protocol check uses an independent decoder or reference encoder written from the protocol's definition,
never Tessera's own tables.

| Protocol / feature | Settings tested | Evidence |
|---|---|---|
| UART 8N1 transmit | 3 Mbaud, 1 Mbaud, 115200; every edge on the exact bit grid | model, RTL, GL |
| UART 8N1 receive | mid-bit sampling with `waitt` | model, RTL, GL |
| SPI host, full duplex | modes 0, 1, 2, 3 (`CPOL`, `CPHA` chosen by program) at 3.75 MHz SCK; rate = 60 MHz / (2 × HALF), HALF 3-16 | model, RTL, GL |
| **SPI target** (the chip is the device) | modes 0, 1, 2 and 3, 2.5 MHz SCK from an outside host model, reply bytes from the host | model, RTL, GL |
| I2C host write, open drain | 100 kHz and 400 kHz, SCL period exact on the clock grid, target ACKs | model, RTL, GL |
| **I2C host, any transaction** | register write, register read with repeated START, ACK/NACK, a missing target (NACK), plain read; **clock stretching** by the target; 100 and 400 kHz | model, RTL, GL |
| **JTAG host** | IDCODE after reset, IR capture, write/read an 8-bit user register, BYPASS delay, against a TAP model (all 16 states) | model, RTL, GL |
| **SWD host** | line reset, JTAG-to-SWD switch, DPIDR read, CTRL/STAT write and read back (ACK and parity both ways), FAULT; no SWDIO contention at any turnaround | model, RTL, GL |
| **PS/2 device and host** | 12.5 kHz: the chip as a keyboard (makes CLK; odd parity from the CRC unit as a 1-bit CRC; waits while the host inhibits) and as a host, at the same time. The host reads a keyboard model and **sends it commands** (set LEDs 0xED 0x02, read ID 0xF2): inhibit, request to send, the keyboard clocks the byte in and acknowledges, answers 0xFA | model, RTL, GL |
| CAN-style bitwise arbitration | two engines on a wired-AND bus; lower ID wins bit-exactly | RTL, GL |
| **CAN 2.0A data frames** | 500 kbit/s: TX (CRC-15 on chip, stuffing, ACK sampled at 75 % of the slot), RX (destuffing, CRC residue, drives the ACK slot), chip to chip, node model to chip, and no-ACK. **Arbitration inside full frames**: two engines start on the same clock, the loser stops driving at the bit it loses and retries after the winner's frame; both frames acknowledged | model, RTL, GL |
| **USB packets** | full speed (12 Mbit/s) and low speed (1.5 Mbit/s). Send: SETUP token (CRC5), DATA0 with a GET_DESCRIPTOR request (CRC16), ACK, DATA1 forcing stuff bits; SE0 EOP exactly 2 bit times. **Receive** (up to 8 data bytes per packet): tokens, data, handshakes from a USB host model, and chip to chip | model, RTL, GL |
| **10BASE-T frames** | 10 Mbit/s. Send: 64-byte frame, preamble, SFD, FCS (CRC-32 on chip, checked with zlib), TP_IDL 2.5 bit times, 100 ns link pulses. **Receive**: Manchester clock recovery, SFD search, FCS checked on chip for frames of any length (64 and 618 bytes tested), a bad FCS caught; the first 8 bytes and the length reported; chip to chip | model, RTL, GL |
| **WS2812 / NeoPixel LEDs** | the bit shape is **one more line-coder table entry** (3 chips per bit: 100 = 0, 110 = 1, 400 ns chips), added after the RTL was finished; 4 LEDs, two frames; an LED-chain model checks every high and low time against the datasheet windows and latches after 50 µs low | model, RTL |
| **DMX512** | 250 kbit/s 8N2: BREAK 176 µs, MARK AFTER BREAK 12 µs, start code and slots; received by another engine on the same wire (a BREAK reads as a low stop bit); a DMX receiver model checks break, MAB and every slot | model, RTL |
| **1-Wire** | standard speed, open drain with pull-up: reset and presence, READ ROM, SKIP ROM + READ SCRATCHPAD, no device; **CRC-8/MAXIM computed by the CRC unit** on chip (residue 0); a DS18B20-like device model checks slot timing | model, RTL |
| **DALI** (IEC 62386-101, logic level) | 1200 bit/s: forward frames from the line coder (Manchester, idle high), **backward frames through the line decoder with clock recovery** (same table); a control-gear model checks every edge interval, answers queries; DAPC, broadcast, no answer | model (full speed and 1/20 time scale), RTL (1/20 time scale) |
| **NEC infrared** | the engine makes the **38 kHz carrier** itself on its time grid; an IR receiver model measures every carrier period (36-40 kHz) and decodes the pulse-distance frame; receive side reads a remote through a demodulator model: frames and repeat codes | model (full speed and 1/20 time scale), RTL (1/20 time scale) |
| CRC | CRC-32/ISO-HDLC, CRC-16/IBM-3740, CRC-15/CAN, CRC-5/USB (catalogue check values) | model, RTL, GL |
| | CRC-16/USB, CRC-8/SMBUS, CRC-8/MAXIM-DOW | model (CRC-8/MAXIM also RTL, inside 1-Wire) |
| Line codings (TX) | NRZ, NRZI, Manchester, differential Manchester, biphase mark, Miller | model, RTL, GL |
| Line decoding (RX) with clock recovery | NRZI + destuffing, Manchester, NRZ + destuffing, transmitter clock ±0.5% off | RTL, GL |
| **A coding the chip was not built for** | inverted Manchester (G. E. Thomas), defined as a table in the test; TX checked against a reference encoder, RX with the same table | model, RTL, GL |
| Three protocols at once | UART TX + SPI host + UART RX on three engines | model, RTL, GL |

Bold rows were added as firmware after the RTL was finished: no Verilog changed. DALI and NEC run at
1/20 of their real durations in the Verilog tests (every timing constant divided by 20, same programs) to keep
simulation short; the Python chip model also runs them at full speed (`sdk/tests/full_scale_trial.py`). The far end of
every new protocol is a device model written from the protocol's specification
([`sdk/tessera/devices.py`](sdk/tessera/devices.py)) that runs on the same board model beside
the Python chip model and beside the Verilog; recorded wires are decoded again independently.
USB and 10BASE-T are logic level (no transceiver or magnetics on chip). Packet protocols are
compiled into a program per packet by the SDK because the host SPI link is slower than the wire;
for the same reason a 10BASE-T receiver reports a frame's header, length and FCS check rather
than every byte, and a USB receiver holds at most 8 data bytes per packet.

**Host bridge:** [`host/pico2-bridge`](host/pico2-bridge) is the Pico 2 firmware between a PC and the chip's
SPI port. Its command handler is tested in CI against a model of the SPI register port, the SDK runs through
it against the chip model (`sdk/tests/test_bridge_e2e.py`), and CI builds the RP2350 image. Not yet run on hardware.

**Not done yet:** FPGA bring-up on the Vicharak Vaaman has not started; there is no hardware
evidence yet. Full-speed USB packets longer than 8 data bytes and full Ethernet payloads need
a faster host link than the SPI register port.

### Waveforms from RTL simulation

Captured by `test/test_figures.py` from the Verilog, decoded by the independent decoders, drawn by
`docs/figures/make_figures.py`. Time axis at the 60 MHz chip clock.

![UART, SPI and I2C](docs/images/protocols.png)

The same 16 bits through six table entries of one block, plus USB-style stuffing:

![Line codings](docs/images/line_codes.png)

![CAN arbitration](docs/images/can_arbitration.png)

Protocols added later as firmware only, with the far end played by device models:

![CAN frame, USB packet, SWD read, I2C clock stretching](docs/images/more_protocols.png)

## Verification

| What | Result |
|---|---|
| Golden model ([`sdk/tessera/engine_model.py`](sdk/tessera/engine_model.py)) vs RTL, every clock, 23 state items | 30 programs (1 directed + 29 random), ~120k instructions, all 44 sub-operations: 0 mismatches. A planted model bug is caught |
| Whole-chip model ([`sdk/tessera/chip_model.py`](sdk/tessera/chip_model.py)) vs RTL pins, clock for clock | 12 scenarios (6 line codings, USB stuffing, UART, SPI modes 0-3): identical. Runs at gate level too |
| cocotb tests (RTL) | 37/37 pass (SRAM build); flip-flop fallback 20 pass, 17 skipped (programs over 16 words) |
| Gate level, on CI's post-layout netlist (commit 0c990ba; the RTL has not changed since a9c56e8) with the PDK cell models | 31/31 functional tests pass, including the 17 Dec protocol tests and chip model == netlist (lockstep reads internal signals, so it is RTL only). The 18 Dec tests (WS2812, DMX512, 1-Wire, DALI, NEC) run in CI's gate-level job from their first push |
| Formal (SymbiYosys) | FIFOs, CRC unit, line coder, line decoder: 4 proofs pass |
| SDK tests (pytest) | 73 pass, plus DALI and NEC at full speed (`sdk/tests/full_scale_trial.py`) |
| Tiny Tapeout CI | harden from scratch, precheck, gate-level test: pass. 0 DRC, LVS and antenna errors |
| Lint | `verilator --lint-only -Wall`: clean |

Details, the bugs verification found, and what is still unverified: [docs/verification.md](docs/verification.md).

## Physical design

![Layout](docs/images/layout.jpg)

*The routed 8x4-tile layout from CI: three IHP 256×32 SRAM macros along the bottom, standard cells above.*

60 MHz at the slow corner (1.08 V, 125 °C) took five design changes (instruction-register pipeline,
pre-decoded opcodes, per-engine pin sync, a slew limit, routing headroom) and a post-routing fix for a
5 nm Via1/Via2 pad notch the router does not see. Worst-case max clock 62.9 MHz, typical 98 MHz;
utilisation 59%. Full story: [docs/decisions.md](docs/decisions.md).

![Timing closure](docs/images/timing_closure.png)

## Quick start

```sh
pip install -e sdk                       # assembler, golden models, host API, drivers (pure Python)
tessera demo uart --text hello           # runs on the simulated chip
tessera demo spi --mode 3
tessera demo i2c --hz 400000
tessera demo crc
tessera asm uart/tx.tas -D BIT=20 --list
python sdk/examples/new_line_code.py     # a new line coding, defined as a table

# RTL and gate level (Icarus 12+, cocotb 2.x)
pip install -r test/requirements.txt
cd test && make                          # RTL
make GATES=yes                           # gate level: PDK_ROOT set, Icarus 13, netlist from the gds action
verilator --lint-only -Wall src/*.v --top-module tt_um_tessera_het
```

A protocol in Python:

```python
from tessera import Tessera
from tessera.protocols import SpiHost
from tessera.regs import uo, ui

dev = Tessera()                          # simulated chip; Tessera.serial(port) for hardware
spi = SpiHost(dev, eng=0, mosi=uo(1), sck=uo(2), miso=ui(4), hz=1_000_000, mode=3)
print(spi.transfer(b"hi"))
```

## Jane Street deliverables

| Required | Where |
|---|---|
| RTL | [`src/`](src/) (Verilog-2005) |
| Tests | [`test/`](test/) (cocotb), [`sdk/tests/`](sdk/tests/) (pytest), [`formal/`](formal/) (SymbiYosys) |
| Passing GDS and precheck | the `gds` action on every push ([info.yaml](info.yaml), [src/config.json](src/config.json)) |
| Gate-level simulation | `gl_test` in the `gds` action, same tests as RTL |
| Architecture and ISA | [docs/architecture.md](docs/architecture.md), [docs/isa.md](docs/isa.md) |
| Assembler / toolchain with example programs | [`sdk/`](sdk/) (`tessera asm`), [programs](sdk/tessera/programs/), [examples](sdk/examples/) |
| Golden model | [`sdk/tessera/engine_model.py`](sdk/tessera/engine_model.py), [`sdk/tessera/chip_model.py`](sdk/tessera/chip_model.py) |
| Verification write-up | [docs/verification.md](docs/verification.md), [docs/writeup.md](docs/writeup.md) |
| How AI was used | [docs/ai-use.md](docs/ai-use.md), and the agent rules in [CLAUDE.md](CLAUDE.md) |
| Datasheet | [docs/info.md](docs/info.md) |

## Repository layout

```
src/        RTL: top, engine, line coder, line decoder, CRC, FIFO, program memory, host SPI, timebase
test/       cocotb tests and testbench; test/sram_model/ holds IHP's SRAM models (unchanged)
sdk/        Python SDK: assembler, golden models, host API, drivers, decoders, programs, examples, tests
formal/     SymbiYosys proofs
fpga/       Vicharak Vaaman (Efinix Trion T120) wrapper
docs/       architecture, ISA, verification, decisions, AI use, datasheet, figures, layout reports
librelane_plugin_*.py, odb_*.py
            LibreLane steps the gds action loads from the repo root: SRAM power stripes
            (from the Tiny Tapeout SRAM example) and the Via1/Via2 notch fix
```

## Credits

Built on the [Tiny Tapeout IHP Verilog template](https://github.com/TinyTapeout/ttihp-verilog-template)
and the [CMOS5L SRAM example](https://github.com/TinyTapeout/ttihp-cmos5l-sram-example)
(SRAM power step adapted there from Ken Pettit's PRISM design). Team: Het Bhavsar, Krupal. Apache-2.0.
