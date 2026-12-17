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
| I2C host write, open drain | 100 kHz and 400 kHz, SCL period exact on the clock grid, target ACKs | model, RTL, GL |
| | NACK detected (no target at the address) | model |
| CAN-style bitwise arbitration | two engines on a wired-AND bus; lower ID wins bit-exactly | RTL, GL |
| CRC | CRC-32/ISO-HDLC, CRC-16/IBM-3740, CRC-15/CAN, CRC-5/USB (catalogue check values) | model, RTL, GL |
| | CRC-16/USB, CRC-8/SMBUS | model |
| Line codings (TX) | NRZ, NRZI, Manchester, differential Manchester, biphase mark, Miller | model, RTL, GL |
| Line decoding (RX) with clock recovery | NRZI + destuffing, Manchester, NRZ + destuffing, transmitter clock ±0.5% off | RTL, GL |
| USB-style bit layer | NRZI + stuff a 0 after six 1s + CRC-16 over data bits only | model, RTL, GL |
| CAN-style stuffing | complement after five equal bits | model, RTL, GL |
| **A coding the chip was not built for** | inverted Manchester (G. E. Thomas), defined as a table in the test; TX checked against a reference encoder, RX with the same table | model, RTL, GL |
| Three protocols at once | UART TX + SPI host + UART RX on three engines | model, RTL, GL |

**Not done yet:** I2C read and clock stretching, SPI target, full CAN frames, full USB packets (SYNC/PID/EOP),
10BASE-T frames, JTAG, SWD, PS/2. FPGA bring-up on the Vicharak Vaaman has not started; no hardware evidence yet.

### Waveforms from RTL simulation

Captured by `test/test_figures.py` from the Verilog, decoded by the independent decoders, drawn by
`docs/figures/make_figures.py`. Time axis at the 60 MHz chip clock.

![UART, SPI and I2C](docs/images/protocols.png)

The same 16 bits through six table entries of one block, plus USB-style stuffing:

![Line codings](docs/images/line_codes.png)

![CAN arbitration](docs/images/can_arbitration.png)

## Verification

| What | Result |
|---|---|
| Golden model ([`sdk/tessera/engine_model.py`](sdk/tessera/engine_model.py)) vs RTL, every clock, 23 state items | 30 programs (1 directed + 29 random), ~120k instructions, all 44 sub-operations: 0 mismatches. A planted model bug is caught |
| Whole-chip model ([`sdk/tessera/chip_model.py`](sdk/tessera/chip_model.py)) vs RTL pins, clock for clock | 12 scenarios (6 line codings, USB stuffing, UART, SPI modes 0-3): identical. Runs at gate level too |
| cocotb tests (RTL) | 21/21 pass (SRAM build); flip-flop fallback 19 pass, 2 skipped (programs over 16 words) |
| Gate level, on CI's post-layout netlist (commit a196c7d) with the PDK cell models | 20/20 functional tests pass, including chip model == netlist (lockstep reads internal signals, so it is RTL only) |
| Formal (SymbiYosys) | FIFOs, CRC unit, line coder, line decoder: 4 proofs pass |
| SDK tests (pytest) | 36 pass |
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
