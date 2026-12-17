# Tessera — every layer of a wire protocol, programmable

*Submission draft for the Jane Street × Tiny Tapeout protocol emulator ASIC competition.
Numbers marked (measured) come from this repo's tests and LibreLane runs; anything else is labelled.*

## 1. The idea in one paragraph

Most programmable I/O blocks (RP2040 PIO and its descendants) make *timing and framing*
programmable, but leave *line coding* and *integrity* to software or to a fixed menu. Tessera makes
all four layers programmable in hardware:

| Layer | Question | Tessera mechanism |
|---|---|---|
| Timing | when does a bit move? | `waitt`: wait for an absolute timebase value, so edges land on an exact clock grid whatever path the code takes |
| Line coding | what does a bit look like on the wire? | a line coder **and decoder** driven by one 16-bit table + bit stuffing; NRZ, NRZI, Manchester, differential Manchester, biphase-mark, Miller are just table values |
| Integrity | is the frame intact? | CRC unit with any width 1-32, polynomial, init, reflection, xor-out; fed by firmware or tapped from the coder/decoder (data bits only, stuff bits excluded) |
| Framing | what do the bits mean? | firmware on small engines (one 32-bit instruction per clock; jumps 2) |

A protocol the chip was never designed for is a new program plus new table values, not new silicon.

## 2. Architecture

3 engines (parameter), each with a 256 × 32 IHP SRAM program memory, X/Y/ISR/OSR/T registers,
2-deep FIFOs to the host, a line coder, a line decoder with clock recovery, and a CRC unit. Engines
share 24 pins (per-engine ownership mask, open-drain mask), a 32-bit timebase and 8 event lines.
A Raspberry Pi Pico 2 loads programs over SPI. Details: `docs/architecture.md`, ISA: `docs/isa.md`.

## 3. Protocols demonstrated (evidence)

| Protocol / function | Program | Evidence |
|---|---|---|
| UART 8N1 TX, every edge on an exact BIT grid | `uart/tx.tas` | RTL, gate level (measured) |
| UART 8N1 RX | `uart/rx.tas` | RTL, gate level |
| SPI host, modes 0-3, full duplex | `spi/host.tas`, `spi/host_cpha1.tas` | RTL, gate level |
| I2C write to a modelled target at 100 and 400 kHz (START, ACKs, STOP) | `i2c/host_write.tas` | RTL, gate level |
| CAN bitwise arbitration between two engines on a wired-AND bus | `can/arbitrate.tas` | RTL, gate level |
| CRC-32, CRC-16/IBM-3740, CRC-15/CAN, CRC-5/USB catalogue check values | `crc/crc_bytes.tas` | RTL, gate level |
| 6 line codings from one table-driven block | `line/stream.tas` | RTL, gate level |
| USB-style chain: stuffing + NRZI at 5 clocks/bit + CRC16 over data bits | `line/stream.tas` | RTL, gate level |
| Receive USB-style NRZI, 10BASE-T-style Manchester, CAN-style NRZ with the far end's clock ±0.5% off | `rx/frame_rx.tas` | RTL, gate level |
| TX on one engine, RX on another with the same table | both | RTL, gate level |
| UART TX + SPI + UART RX at the same time | three programs | RTL, gate level |
| A coding the chip was not built for (inverted Manchester), defined as a table; TX and RX | `line/stream.tas`, `rx/frame_rx.tas` | RTL, gate level |

## 4. Verification

- **Golden model** (`sdk/tessera/engine_model.py`; whole chip: `sdk/tessera/chip_model.py`): cycle-accurate Python twin of the engine, coder,
  decoder, CRC and FIFOs. The lockstep test compares 23 pieces of state with the RTL every clock:
  30 programs (1 directed + 29 random), 120,933 instructions, all 44 sub-operations (measured).
  A deliberately planted model bug is caught (measured).
- **Directed protocol tests** checked by independent models: reference encoders written from the
  standards, a modelled I2C target, a wired-AND CAN bus, a transmitter with a ±0.5% clock error.
- **Formal** (SymbiYosys): FIFO, CRC, line coder and line decoder invariants proved for all inputs
  (measured). The decoder proof found a real configuration bug, now fixed.
- **Gate level**: all 20 functional tests on CI's post-layout netlist with the PDK cell models (measured),
  including the whole-chip model compared with the netlist's pins clock for clock.
- **Bugs found by this flow**: 7, listed in `docs/verification.md` — including one real RTL bug the
  golden model caught that no directed test had hit.

## 5. Physical design (IHP SG13CMOS5L, 8x4 tiles = 1724.16 × 710.64 µm)

Hardened locally with the same LibreLane version CI uses. What we learned (measured):

1. Timing-driven synthesis (DELAY 4) produced 1.02 mm² of cells, a third of it buffers: does not
   fit. Area-driven synthesis: 0.56 mm² with 4 engines, and setup slack stayed positive after CTS.
2. With 4 engines, global routing hit 112% on Metal3 (tiles route on Metal1-4 only).
3. Fixes: pin groups without wrap-around, IN/OUT/ALU sharing 2 shifters instead of 6 (proved
   equivalent by the lockstep test), and 3 engines. Global routing: Metal3 78.7%, overflow down
   from ~41,800 to ~3,900.

4. Shared read-back and pin buses became OR-chains (engine 2 → 1 → 0 → pads), so no wide bus
   crosses the die more than once: Metal3 73.7 %, overflow 33.
5. Final run (16 Dec): detailed routing 0 violations, 0 antenna nets, **LVS clean**, **Tiny
   Tapeout precheck clean** (KLayout SG13CMOS5L DRC, pins, boundary, layers). Hold positive in all
   corners.
6. First timing result: 73 MHz typical but only 45 MHz at the slow corner (1.08 V, 125 °C): the
   SRAM's 5.5 ns clock-to-output sat on every path. Fixes, each measured: an instruction register
   (jumps now cost 2 clocks, still data-independent), per-engine pin synchronisers, opcode and WAIT
   index pre-decoded into IR, a 1.2 ns max-transition limit (1x gates were driving 0.27 pF nets), and
   resizer/global-route settings. Result: **60 MHz at every corner** — 63 MHz worst case, 98 MHz
   typical, hold positive, 0 routing violations, LVS clean.

Full numbers: `docs/reports/librelane-local-2026-12-15.md`.

## 6. Reprogrammability argument

- New line coding = new 16-bit table, same RTL, same program (`line/stream.tas` runs all six).
- New CRC = new configuration, same program (four catalogue CRCs from `crc/crc_bytes.tas`).
- Receive path reuses the transmit table: anything Tessera can send, it can decode.
- Blind test (planned after the RTL tag): an outside person picks a protocol; we implement it in firmware only.

## 7. How AI was used

See `docs/ai-use.md`. Every AI-written change was gated by tests against independent references,
the golden model, gate-level simulation and the real layout flow.

## 8. Limitations (honest)

- 3 engines, not 4 (routing). Pin groups do not wrap past pin 23.
- Receiver: edge-resynchronized clock recovery (USB-style), not a filtered DPLL; K = 1 codings decode
  idle bits until end-of-frame (firmware frames by length/CRC); no hardware USB EOP detection.
- Host SPI link ~1.4 Mbit/s today: demos use frames that fit the FIFOs, not continuous streams.
- Not yet: silicon, FPGA demo, blind test.
