<div align="center">

# Tessera

**A programmable protocol emulator chip. Every layer of a wire protocol is software.**

IHP SG13CMOS5L 130 nm · Tiny Tapeout 8×4 tiles · 3 protocol engines · 60 MHz at every corner

[![gds](../../workflows/gds/badge.svg)](../../actions/workflows/gds.yaml)
[![test](../../workflows/test/badge.svg)](../../actions/workflows/test.yaml)
[![formal](../../workflows/formal/badge.svg)](../../actions/workflows/formal.yaml)
[![fpga](../../workflows/fpga/badge.svg)](../../actions/workflows/fpga.yaml)
[![pico2-bridge](../../workflows/pico2-bridge/badge.svg)](../../actions/workflows/pico2-bridge.yaml)
[![docs](../../workflows/docs/badge.svg)](../../actions/workflows/docs.yaml)

[Architecture](docs/architecture.md) · [ISA](docs/isa.md) · [Verification](docs/verification.md) ·
[Write-up](docs/writeup.md) · [Decisions](docs/decisions.md) · [FPGA](fpga/vaaman/README.md) · [SDK](sdk/README.md)

</div>

---

Tessera is our entry to Jane Street's
[protocol emulator ASIC competition](https://blog.janestreet.com/protocol-emulator-asic-competition/).
Nothing in it knows what UART, SPI, I2C, CAN or USB is: every protocol below is a program plus
table entries and configuration, and the ones in **bold** were written *after* the engines' Verilog was
finished.

## At a glance

| | |
|---|---|
| **Engines** | 3, each with 256 × 32 program SRAM, 2+2-deep FIFOs, X/Y/ISR/OSR, side-set, events |
| **Timing** | absolute-time I/O: `waitt` lands every edge on an exact clock grid, whatever path the code took |
| **Line coding** | a table-driven coder *and* decoder (clock recovery, stuffing): a new coding is 16 bits of data |
| **Integrity** | CRC of any width 1-32: polynomial, init, reflection, xor-out; fed by firmware or tapped from the wire |
| **Host link** | SPI v2, up to 7.5 MHz, a FIFO status byte in every frame: **~344 clocks per word, 4× v1** |
| **Silicon** | 60 MHz signed off at the slow corner (1.08 V, 125 °C, 62.8 MHz max); 0 DRC / LVS / antenna errors; 61.5 % utilization; 0.23 mV static IR drop |
| **Verification** | golden model in lockstep with the RTL every clock; 39 cocotb tests; 4 formal proofs; gate level on the routed netlist; 73 SDK tests |
| **Hardware path** | Vaaman FPGA build (Trion T120) and Pico 2 bridge firmware, both built and simulated in CI |

## Every layer is programmable

| Layer | How |
|---|---|
| *When* bits move | `waitt` waits for a timestamp on a 32-bit timebase. Jitter-free by construction: a UART at 3 Mbaud and a 38 kHz IR carrier come from the same instruction |
| *How* bits look | a 16-bit table maps (previous bit, bit) to 1-4 chips. NRZ, NRZI, Manchester, differential Manchester, biphase mark, Miller, WS2812 are entries. The receiver uses the **same table**, so anything Tessera sends it can also decode |
| *Whether* bits survive | the CRC unit: CRC-5/USB, CRC-8/MAXIM, CRC-15/CAN, CRC-16, CRC-32 and any other, residue checks on receive |
| *What* bits mean | firmware: 14 opcodes, 2-clock branches, deterministic cycle counts |

No UART, SPI or I2C block exists in the RTL. That is the competition's rule, and it is also the point.

![Block diagram](docs/images/architecture.png)

## Protocols, and how we know they work

Evidence levels: `model` (golden model) → `RTL` (cocotb on the Verilog) → `formal` → `GL` (gate level on the
post-layout netlist from CI) → `FPGA` → `silicon`. **Nothing is claimed beyond its level.** Every check
uses an independent decoder or a device model written from the protocol's own specification, never
Tessera's tables.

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
| **WS2812 / NeoPixel LEDs** | the bit shape is **one more line-coder table entry** (3 chips per bit: 100 = 0, 110 = 1, 400 ns chips), added after the RTL was finished; 4 LEDs, two frames; an LED-chain model checks every high and low time against the datasheet windows and latches after 50 µs low | model, RTL, GL |
| **DMX512** | 250 kbit/s 8N2: BREAK 176 µs, MARK AFTER BREAK 12 µs, start code and slots; received by another engine on the same wire (a BREAK reads as a low stop bit); a DMX receiver model checks break, MAB and every slot | model, RTL, GL |
| **1-Wire** | standard speed, open drain with pull-up: reset and presence, READ ROM, SKIP ROM + READ SCRATCHPAD, no device; **CRC-8/MAXIM computed by the CRC unit** on chip (residue 0); a DS18B20-like device model checks slot timing | model, RTL, GL |
| **DALI** (IEC 62386-101, logic level) | 1200 bit/s: forward frames from the line coder (Manchester, idle high), **backward frames through the line decoder with clock recovery** (same table); a control-gear model checks every edge interval, answers queries; DAPC, broadcast, no answer | model (full speed and 1/20 time scale), RTL and GL (1/20 time scale) |
| **NEC infrared** | the engine makes the **38 kHz carrier** itself on its time grid; an IR receiver model measures every carrier period (36-40 kHz) and decodes the pulse-distance frame; receive side reads a remote through a demodulator model: frames and repeat codes | model (full speed and 1/20 time scale), RTL and GL (1/20 time scale) |
| CRC | CRC-32/ISO-HDLC, CRC-16/IBM-3740, CRC-15/CAN, CRC-5/USB (catalogue check values) | model, RTL, GL |
| | CRC-16/USB, CRC-8/SMBUS, CRC-8/MAXIM-DOW | model (CRC-8/MAXIM also RTL and GL, inside 1-Wire) |
| Line codings (TX) | NRZ, NRZI, Manchester, differential Manchester, biphase mark, Miller | model, RTL, GL |
| Line decoding (RX) with clock recovery | NRZI + destuffing, Manchester, NRZ + destuffing, transmitter clock ±0.5% off | RTL, GL |
| **A coding the chip was not built for** | inverted Manchester (G. E. Thomas), defined as a table in the test; TX checked against a reference encoder, RX with the same table | model, RTL, GL |
| Three protocols at once | UART TX + SPI host + UART RX on three engines | model, RTL, GL |


**Bold rows** were added as firmware after the engines' Verilog was finished (17 Dec, commit `a9c56e8`).
None of the commits that added them touches `src/` (check with `git diff --stat <commit>^ <commit> -- src`
for `ce72130`, `0c990ba`, `4d7016e`). The engine RTL changed twice after them, for the host link and for
timing, not for any protocol: SPI v2 added a FIFO-status port (`80d7abf`), and the jump-condition flags
became registers (`0ce5826`, same behaviour clock for clock: the lockstep test against the golden model
passes). Gate level covers every row, on CI's post-layout netlist of commit `6cad7e8`. DALI and NEC run at 1/20 of their real
durations in the Verilog tests (every timing constant divided by 20, same programs); the Python chip model
also runs them at full speed. USB and 10BASE-T are logic level (no transceiver or magnetics on chip), and
a USB receiver keeps up to 8 data bytes per packet; a 10BASE-T receiver reports header, length and FCS.

### Waveforms from RTL simulation

Captured by `test/test_figures.py` from the Verilog, decoded by the independent decoders, drawn by
`docs/figures/make_figures.py`. Time axis at the 60 MHz chip clock.

![UART, SPI and I2C](docs/images/protocols.png)

The same 16 bits through six table entries of one block, plus USB-style stuffing:

![Line codings](docs/images/line_codes.png)

![CAN arbitration](docs/images/can_arbitration.png)

Protocols added later as firmware only, with the far end played by device models:

![CAN frame, USB packet, SWD read, I2C clock stretching](docs/images/more_protocols.png)

## Host link: SPI v2

| | v1 (until 17 Dec) | **v2 (18 Dec)** |
|---|---|---|
| SCK | ≤ clk/16 (3.75 MHz) | **≤ clk/8 (7.5 MHz)**: MISO launched after rising edges |
| Push or pop one FIFO word | read STATUS, then access: ~1,400 clocks | **one frame, ~344 clocks** |
| Flow control | separate STATUS reads | **status byte on MISO in every frame**, captured when CS_N falls |
| Races | host's STATUS can go stale | **none by construction**: the push or pop happens only if that same captured byte allowed it |

The first v2 draft lost words in our own tests (a FIFO that filled during the command byte was popped while
the host had already seen "empty"); gating the action on the captured byte fixed the class of bug, and a
dedicated test now checks it. Old clk/16 hosts still work. Spec: [ISA, host interface](docs/isa.md).

## Verification

| What | Result |
|---|---|
| Golden model ([`engine_model.py`](sdk/tessera/engine_model.py)) vs RTL, every clock, 23 state items | 30 programs (1 directed + 29 random), ~120k instructions, all 44 sub-operations: 0 mismatches. A planted model bug is caught |
| Whole-chip model ([`chip_model.py`](sdk/tessera/chip_model.py)) vs RTL pins, clock for clock | 12 scenarios (6 line codings, USB stuffing, UART, SPI modes 0-3): identical |
| cocotb tests (RTL, host at the v2 maximum SCK = clk/8) | 39/39 pass; flip-flop program memory fallback 22 pass, 17 skip (programs over 16 words); the old clk/16 host rate still passes |
| Gate level on CI's post-layout netlist, PDK cell models | 38/38 on commit `6cad7e8` (lockstep reads internal signals: RTL only); re-run by `gds` on every push that can change the layout |
| Formal (SymbiYosys) | FIFOs, CRC unit, line coder, line decoder: 4 proofs pass |
| SDK tests (pytest) | 73 pass, plus DALI and NEC at full speed |
| FPGA build | cocotb simulation of the Vaaman build; Yosys `synth_efinix` fit (~12 % of a T120, 6 block RAMs) |
| Host bridge | C command handler against a model of the SPI port; the SDK through it to the chip model |
| Tiny Tapeout CI | harden from scratch, precheck, gate-level test: pass; 0 DRC, LVS and antenna errors |
| Static IR drop (OpenROAD PDNSim on the final layout, [`flow/irdrop.sh`](flow/irdrop.sh)) | 0.23 mV worst over three corners; every VPWR and VGND shape connected ([report](docs/reports/irdrop.md)) |
| Logic-analyzer kit ([`fpga/vaaman/capture`](fpga/vaaman/capture/README.md)) on the chip model | 13/13 demos decoded from emulated 24 MS/s captures |
| Lint | `verilator --lint-only -Wall`: clean |

The bugs verification found, and what is still unverified: [docs/verification.md](docs/verification.md).

## Physical design

![Routed layout](docs/images/layout.jpg)

*The routed GDS from CI (commit `6cad7e8`): three IHP 256×32 SRAM macros, one program memory per engine, along the
bottom; standard cells and five metal layers above. The zoom shows SRAM 0's pins meeting the standard-cell rows.*

![Placement by block](docs/images/floorplan.png)

*Every placed cell, coloured by the engine and the block it belongs to (from the net names in the final netlist).
The placer gave each engine its own region, and each engine carries its own line coder, CRC unit and FIFOs.
Both figures: `python3 docs/figures/make_layout.py <LibreLane run dir>`.*

60 MHz at the slow corner took an instruction-register pipeline, pre-decoded opcodes, per-engine pin
sync, a slew limit, routing headroom, jump-condition flags as registers and repair margins, plus a
post-routing fix for a 5 nm Via1/Via2 pad notch the router does not see. Commit `6cad7e8`: 62.8 MHz
worst case (1.08 V, 125 °C), 99.1 MHz typical, 148.8 MHz fast; 0.594 mm² of standard cells and
0.148 mm² of SRAM on 1.225 mm² (61.5 %); 0.23 mV static IR drop. Story and numbers:
[docs/decisions.md](docs/decisions.md).

![Timing closure](docs/images/timing_closure.png)

## Hardware path

```
PC ──USB── Pico 2 (host/pico2-bridge) ──SPI 7.5 MHz── Vaaman FPGA (fpga/vaaman) ── protocol pins
```

| Piece | Status |
|---|---|
| [`fpga/vaaman`](fpga/vaaman/README.md): top level, pin plan from Vicharak's pinout guide, Efinity project, SDC, Interface Designer script, bring-up script | simulated and synthesized in CI; Efinity place and route and the board: **not yet** |
| [`host/pico2-bridge`](host/pico2-bridge/README.md): USB serial to SPI v2, push/drain with on-Pico flow control | tested natively and through the SDK in CI; RP2350 image built in CI; **not yet on hardware** |
| [`fpga/vaaman/capture`](fpga/vaaman/capture/README.md): 13 protocol demos recorded with a logic analyzer (sigrok) and checked by the same independent decoders and device models as the simulations | runs in CI on the chip model with an emulated 24 MS/s analyzer; **not yet on hardware** |

**There is no hardware evidence yet.** Bring-up and the protocol checks are scripts that write their
own reports: [fpga/vaaman/README.md](fpga/vaaman/README.md#bring-up-in-order).

## Quick start

```sh
pip install -e sdk                       # assembler, golden models, host API, drivers (pure Python)
tessera demo uart --text hello           # on the simulated chip
tessera demo spi --mode 3
tessera asm uart/tx.tas -D BIT=20 --list
python sdk/examples/new_line_code.py     # a new line coding, defined as a table

pip install -r test/requirements.txt     # Icarus 12+, cocotb 2.x
cd test && make                          # RTL, host at SCK = clk/8
make GATES=yes                           # gate level (PDK_ROOT, Icarus 13, netlist from the gds action)
cd ../fpga/vaaman/sim && make            # the FPGA build in simulation
```

```python
from tessera import Tessera
from tessera.protocols import Ws2812
from tessera.regs import uo

dev = Tessera()                          # simulated chip; Tessera.serial("/dev/ttyACM0") for hardware
Ws2812(dev, eng=0, pin=uo(1)).show([(255, 0, 0), (0, 255, 0), (0, 0, 255)])
```

## Jane Street deliverables

| Required | Where |
|---|---|
| RTL | [`src/`](src/) (Verilog-2005) |
| Tests | [`test/`](test/) (cocotb), [`sdk/tests/`](sdk/tests/) (pytest), [`formal/`](formal/) (SymbiYosys), [`fpga/vaaman/sim`](fpga/vaaman/sim) |
| Passing GDS and precheck | the `gds` action on every push ([info.yaml](info.yaml), [src/config.json](src/config.json)) |
| Gate-level simulation | `gl_test` in the `gds` action, same tests as RTL |
| Architecture and ISA | [docs/architecture.md](docs/architecture.md), [docs/isa.md](docs/isa.md) |
| Assembler / toolchain with example programs | [`sdk/`](sdk/) (`tessera asm`), [programs](sdk/tessera/programs/), [examples](sdk/examples/) |
| Golden model | [`engine_model.py`](sdk/tessera/engine_model.py), [`chip_model.py`](sdk/tessera/chip_model.py) |
| Write-up | **[docs/writeup.md](docs/writeup.md)** (start here), [docs/verification.md](docs/verification.md), [blind test](docs/blind-test.md) |
| How AI was used | [docs/ai-use.md](docs/ai-use.md), and the agent rules in [CLAUDE.md](CLAUDE.md) |
| Datasheet | [docs/info.md](docs/info.md) |

## Repository layout

```
src/            RTL: top, engine, line coder, line decoder, CRC, FIFO, program memory, host SPI, timebase
test/           cocotb tests and testbench; test/sram_model/ holds IHP's SRAM models (unchanged)
sdk/            Python SDK: assembler, golden models, host API, drivers, device models, decoders, programs
formal/         SymbiYosys proofs
fpga/vaaman/    Vaaman FPGA build: rtl, pin plan, Efinity project, simulation, synthesis, bring-up
host/           Pico 2 bridge firmware (USB serial -> host SPI v2) and its tests
docs/           architecture, ISA, verification, decisions, write-up, AI use, datasheet, figures, reports
librelane_plugin_*.py, odb_*.py
                LibreLane steps for the gds action: SRAM power stripes (from the Tiny Tapeout SRAM
                example) and the Via1/Via2 notch fix
```

## Credits

Built on the [Tiny Tapeout IHP Verilog template](https://github.com/TinyTapeout/ttihp-verilog-template)
and the [CMOS5L SRAM example](https://github.com/TinyTapeout/ttihp-cmos5l-sram-example)
(SRAM power step adapted there from Ken Pettit's PRISM design). FPGA pin names and PLL settings from
Vicharak's Vaaman documentation and demo projects. Team: Het Bhavsar, Krupal. Apache-2.0.
