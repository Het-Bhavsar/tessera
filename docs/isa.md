# Tessera ISA v1 and register map

**ISA v1, 22 Dec 2026: v0 plus data memory (`ld`, `st`), a register operand for the ALU, `st cfg.NAME`
and engine links.** Every v0 program assembles to the same words and runs with the same timing. The
history below is v0's.

**Status: frozen 15 Dec 2026; receiver added the same day without new opcodes** (implemented in `src/engine.v` + `src/linedec.v`, assembled by `sdk/tessera/asm.py`, specified by `sdk/tessera/engine_model.py`).
Changes after the freeze go in `docs/decisions.md` with a reason.

## Engine model

Each engine has X, Y (32-bit scratch), ISR and OSR (32-bit shift registers with bit counters),
T (32-bit time target), PC, a 2-entry TX FIFO (host → engine) and an RX FIFO (engine → host) of 16 entries on engine 0 and 4 on engines 1-2 (2 entries before VERSION 4),
a CRC unit and a line coder. A stalled instruction retries every clock.

**Cycle rules (v0.1, 16 Dec 2026; deterministic, never data-dependent):**

| Instruction | Clocks |
|---|---|
| any instruction except the three below | 1 + delay (+ stall cycles) |
| `jmp` (taken **or** not taken), `out pc`, `mov pc` | 2 + delay |
| `ld`, `st` (every form) | 3 + delay |
| first instruction after reset / restart | executes on the 3rd clock |

The extra clock comes from the instruction register between program memory and execution, which
is what lets the chip close 60 MHz at the slow corner (1.08 V, 125 °C). A `jmp` costs the same
whether or not it is taken, so branchy bit-banging code keeps exact timing.

Pins are a 24-bit vector: 0-7 `ui_in`, 8-15 `uo_out`, 16-23 `uio`. Pin groups are a base and a count,
not wrapping (base + count must stay within 0-23). An engine drives only pins set in its PINMASK.

## Instruction format

| Bits | Field |
|---|---|
| 31:27 | opcode |
| 26:22 | delay / side-set: top SIDESET_BITS bits are side-set values, the rest are delay cycles after the instruction |
| 21:0 | arguments |

`n` fields are bits 4:0 with 0 meaning 32. `imm16` is bits 15:0.

| Op | Assembly | Arguments | Action |
|---|---|---|---|
| 0 | `jmp [cond,] label` | [21:19] cond, [7:0] target | cond: always, `!x`, `x--`, `!y`, `y--`, `x!=y`, `pin` (JMP_PIN high), `!osre` (OSR not empty). `x--`/`y--` jump if nonzero, then decrement |
| 1 | `wait pol src idx` | [21] pol, [20:18] src, [4:0] idx | stall until source == pol. src: `gpio` (absolute pin 0-23, or virtual pin 24-31 below), `pin` (relative to IN_BASE), `evt` (event line), `lcidle`, `crcidle`, `txready` |
| 2 | `waitt imm16` | [15:0] | stall until `now - T` ≥ 0 (signed), then T += imm16 |
| 3 | `in src, n` | [21:19] src, [4:0] n | shift n bits of src into ISR. src: pins x y isr osr now null `line`. `line` takes decoded receiver bits: stalls until n bits, or takes a partial at end of frame. Autopush at PUSH_TH (stalls if RX full) |
| 4 | `out dst, n` | [21:19] dst, [4:0] n | shift n bits out of OSR. dst: pins x y null pindirs pc crc line. Autopull at PULL_TH (stalls if TX empty). `crc` stalls while the CRC is busy; `line` stalls while the coder buffer is full |
| 5 | `push [iffull] [block\|noblock]` | [21] iffull, [20] block | ISR → RX FIFO, clear ISR |
| 6 | `pull [ifempty] [block\|noblock]` | [21] ifempty, [20] block | TX FIFO → OSR (non-blocking on empty copies X) |
| 7 | `mov dst, [~\|::]src` | [21:19] dst, [18:17] op, [16:14] src | dst: pins x y isr osr t pindirs pc; op: none, invert (`~`), bit-reverse (`::`); src: pins x y isr osr now crc stamp |
| 8 | `set dst, imm16` | [21:19] dst | dst: pins, x, y, pindirs, `t` (T = now + imm), `xhi`, `yhi` (upper half), `tadd` (T += imm) |
| 9 | `add/sub/and/or/xor/shl/shr x\|y, imm16`, `add/sub/and/or/xor x, y` (or `y, x`) | [21:19] op, [18] y, [17] register operand | ALU with a zero-extended immediate, or (v1) with the other scratch register. Shifts always take the immediate |
| 10 | `stamp` | — | ISR = time of the last edge on EDGE_PIN; ISR count = 32 |
| 11 | `crcinit` | — | CRC = CRC_INIT |
| 12 | `lc on\|off\|flush`, `lc rxon\|rxoff\|rxclr` | [4] receiver, [0] enable, [1] flush/clear | line coder (TX) or line decoder (RX) control; `rxon` also clears |
| 13 | `evt set\|clr idx` | [21] set, [2:0] idx | drive one of 8 event lines (shared by all engines) |
| 14 | `ld[b] dst, [addr]` | [21:20] base, [19] byte, [18] increment, [15:14] dst, [9:0] offset | dst (x y isr osr) = word or zero-extended byte from this engine's memory. isr and osr get bit count 0, as after `mov` |
| 15 | `st[b] [addr], src` | the same, [16:14] src (list of `mov`) | memory word or byte = src. Base 3: `st cfg.NAME, src` writes configuration register [3:0] |
| 16-31 | reserved | | executes as a no-op |

**Data memory (v1).** An engine's 256 words hold its program and its data. `ld`/`st` use word addresses
0-255, `ldb`/`stb` byte addresses 0-1023 (byte 0 = bits 7:0 of word 0). The address is the base register
(none, x or y; low 8 or 10 bits) **OR** the offset, so a table should start at a multiple of its size:
`[x + 64]` is right for x = 0-63. `[x++]` adds 1 to the low 10 bits of x afterwards. A store that hits the
program changes it. `.word`, `.bytes` and `.org` place data in a program. An `ld`/`st` waits while the host
writes this engine's memory or configuration, and only then; other host traffic never delays it.

**Self-configuration (v1).** `st cfg.NAME, src` (pin side shift mask od lc lcdiv cpoly cinit ccfg cxor) writes
this engine's own register, with the same layout as from the host. The next instruction sees it. An engine
can so change its bit rate, line code, CRC or pins in the middle of a protocol.

Side-set applies while the instruction is presented, including while it stalls.

**Virtual pins 24-31** (for `wait pol gpio N` and JMP_PIN): 24 RXEOF, 25 RXERR (code violation,
bad stuff bit or overflow), 26 RXACTIVE, 27 RXBITS (decoded bits waiting), 28 LCIDLE, 29 CRCBUSY,
30 TXEMPTY, 31 always 0. The assembler knows these names.
Bits for OUT/IN to `crc` and `line` travel in wire order: shift-right sends bit 0 first, shift-left sends bit 31 first.
`in line, n` takes the n oldest received bits with the first one in bit 0 of the n (with IN shift left they
land in ISR[n-1:0] in that order; reverse with `mov x, ::isr` when the wire is MSB first, as `dali/ctrl.tas` does).

## Host interface (SPI v2, 18 Dec 2026)

SPI mode 0, MSB first, on ui[0] SCK, ui[1] CS_N, ui[2] MOSI, uo[0] MISO. One frame = CS_N low for
40 SCK cycles:

| Bits | MOSI (host to chip) | MISO (chip to host) |
|---|---|---|
| 39..32 | {rw, addr[6:0]} (rw = 1 write) | **status byte**, captured when CS_N falls |
| 31..0 | write data | read data (zeros for writes) |

Status byte: bits 7:6 engine 0, 5:4 engine 1, 3:2 engine 2, each {TX FIFO has space, RX FIFO has
data}; bits 1:0 always `01` (a stuck MISO reads 0x00 or 0xFF). **The captured byte is also the
decision:** a TXFIFO write only pushes, and an RXFIFO read only pops, if this frame's status byte said
the FIFO had room / data. So one frame both moves a word and tells the host whether it moved; a FIFO that
changes during the frame cannot make the two disagree (no lost or duplicated words).

Timing: SCK up to clk/8 (7.5 MHz at 60 MHz); SCK high and low at least 4 clocks each; CS_N low at least
8 clocks before the first rising edge; CS_N high at least 8 clocks between frames. MISO changes 3-6
clocks after a rising edge and is sampled on the next one. (v1, before 18 Dec: no status byte, MISO
changed after falling edges, SCK up to clk/16, and every push or pop needed a STATUS read first:
~1,400 clocks per FIFO word; v2: ~344.)

**Quad mode** (VERSION 5, 20 Dec 2026). HOSTCFG[0] = 1 makes the next frames quad; the mode is
latched when CS_N falls, so a frame is all one mode, and the frame that writes HOSTCFG still uses the
old one. The same 40 bits move 4 per rising edge: lanes {3,2,1,0} are MOSI {ui7, ui6, ui5, ui2} and
MISO {uo7, uo6, uo5, uo0}, lane 3 = the most significant bit of each nibble. Edges 1-2: command
nibbles in, status nibbles out (bits 7:4 before edge 1); edges 3-10: data nibbles, MSB nibble first.
Read data is fetched after edge 2 and is on the lanes before edge 3, as in one-lane mode after edge 8.
Same SCK rule (<= clk/8); a frame is ~104 clocks instead of ~344 (~18.5 Mbit/s of FIFO words at
60 MHz). The status byte and its push/pop gating are unchanged.

## Host registers (SPI, 7-bit address)

Global:

| Addr | Name | Access | Bits |
|---|---|---|---|
| 0x00 | ID | R | 0x54455331 "TES1" |
| 0x01 | VERSION | R | 6 (data memory, engine links; 5 = quad host link, 4 = 16-word RX FIFOs, 3 = host SPI v2 with 2-word RX FIFOs) |
| 0x02 | TIMEBASE | R | clocks since reset |
| 0x03 | SCRATCH | RW | |
| 0x04 | GPIO_OUT | RW | pin vector bits 23:9, for pins no engine owns (8:0 read 0) |
| 0x05 | GPIO_OE | RW | pin vector bits (only uio 23:16 have output enables) |
| 0x06 | PINS_IN | R | synchronized pin vector |
| 0x07 | CTRL | RW | [3:0] engine enable; write [11:8] = 1 to restart engines (PC = 0, registers cleared); write [19:16] = 1 to flush an engine's buffers: TX and RX FIFOs emptied, the line coder and line decoder cleared as by `lc flush` / `lc rxclr` (VERSION 5; restart alone keeps them, so data can be queued before a start) |
| 0x08 | IMEM_ADDR | RW | [7:0] address, [9:8] engine |
| 0x09 | IMEM_DATA | W | write instruction, address auto-increments |
| 0x0A | EVENTS | RW | 8 event lines |
| 0x0B | CAPS | R | [18] data memory (`ld`/`st`), [19] engine links, [3:0] engines, [11:8] program address bits (4 = 16 words flop build, 8 = 256 words SRAM build), [15:12] engine 0's RX FIFO address bits (4 = 16 words), [16] status byte (host SPI v2), [17] quad host link, [23:20] RX FIFO address bits of engines 1+ (2 = 4 words) |
| 0x0C | HOSTCFG | RW | [0] quad host link: from the next frame, 4 lanes each way (MOSI lanes 3:1 = ui[7:5], MISO lanes 3:1 = uo[7:5]); engines lose uo[7:5] while it is set |
| 0x0D | LINK | RW | engine links (v1), 2 bits per engine: [1:0] engine 0, [3:2] engine 1, [5:4] engine 2. 0 = its RX FIFO goes to the host; k = into engine k-1's TX FIFO |

**Engine links.** A linked engine's pushes become another engine's pulls inside the chip, one word every
few clocks, with no host. The status byte shows the host no data on a linked RX FIFO and no space on a TX
FIFO that a link feeds, and pops and pushes there do nothing, so the two never mix. Queue start-up words
before setting LINK. The mover gives way to host accesses.

Engine e (0 to NENG-1; NENG = 3, read CAPS) at base 0x10 × (e + 1). Configuration registers are write-only:

| Off | Name | Access | Bits |
|---|---|---|---|
| 0x0 | TXFIFO | W | push, if the frame's status byte showed space |
| 0x1 | RXFIFO | R | pop, if the frame's status byte showed data |
| 0x2 | STATUS | R | [7:0] PC, [8] valid, [9] stalled, [10] coder idle, [11] CRC busy, [14:12] TX count, [17:15] RX count (saturates at 7: 7 means 7 or more words waiting), [18] coder on, [19] RX active, [20] RX end of frame, [21] RX error, [27:22] RX bits waiting, [28] RX word dropped: sticky, set when a non-blocking `push` met a full RX FIFO, cleared by restart (VERSION 5) |
| 0x3 | PINCFG | W | [4:0] OUT_BASE, [9:5] OUT_COUNT, [14:10] IN_BASE, [19:15] SET_BASE, [22:20] SET_COUNT, [27:23] JMP_PIN |
| 0x4 | SIDECFG | W | [4:0] SIDE_BASE, [7:5] SIDESET_BITS (0-4), [12:8] EDGE_PIN |
| 0x5 | SHIFTCFG | W | [0] IN shift right, [1] OUT shift right, [2] autopush, [3] autopull, [9:4] PUSH_TH, [15:10] PULL_TH (0 = 32) |
| 0x6 | PINMASK | W | [23:0] pins this engine drives |
| 0x7 | ODMASK | W | [23:0] open-drain pins (drive low only; a 1 releases) |
| 0x8 | LC_CFG | W | [15:0] table, [17:16] chips-1, [18] toggle mode, [19] idle level, [20] differential, [25:21] pin, [26] CRC tap, [30:27] stuff N, [31] stuff mode |
| 0x9 | LC_DIV | W | [15:0] clocks per chip (TX and RX); receiver: [20:16] RX pin, [21] align (first edge starts chip 1), [25:22] end-of-frame chips without an edge (0 = 16), [26] CRC taps the receiver, [27] invert input |
| 0xA | CRC_POLY | W | |
| 0xB | CRC_INIT | W | |
| 0xC | CRC_CFG | W | [4:0] width-1, [5] reflect output |
| 0xD | CRC_XOR | W | [0] 1 = invert the result (v1; before, a 32-bit xor-out. Other values: `xor` in the program) |
| 0xE | CRC_RESULT | R | |
| 0xF | X | R | debug |

## Receiver (line decoder)

Uses the same LC_CFG table, chip count, mode and stuffing as the transmitter. Clock recovery: the
chip-phase counter restarts on every input edge and samples each chip in its middle; between edges it
free-runs at LC_DIV. Tested with the far end's clock ±0.5% off (USB-style NRZI, 10BASE-T-style
Manchester, CAN-style NRZ). Known limit: after the last bit of a K=1 coding (NRZ/NRZI) the receiver
decodes idle chips as bits until end-of-frame; firmware frames by length or CRC. USB EOP (SE0) is not
detected in hardware.

## Line-coder tables used in the tests

Entry `{prev, bit}` → chips (chip 0 first). Toggle mode: 1 = flip the line.

| Coding | Mode | K | (·,0) | (·,1) | Notes |
|---|---|---|---|---|---|
| NRZ | absolute | 1 | 0 | 1 | |
| NRZI (USB) | toggle | 1 | 1 | 0 | 0 = transition |
| Manchester (802.3) | absolute | 2 | 10 | 01 | 10BASE-T; the inverted table gives the G.E. Thomas convention |
| Differential Manchester | toggle | 2 | 11 | 01 | |
| Biphase-mark | toggle | 2 | 10 | 11 | S/PDIF, AES3 |
| Miller | toggle | 2 | (0,0)=10, (1,0)=00 | 01 | needs the previous bit |

Every possible table (139,808 distinct codings) is classified and run through the coder and decoder in the
[Line Code Atlas](line-code-atlas.md), which also lists FM0, pulse-width codes and what a table cannot express.
