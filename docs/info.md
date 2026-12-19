## How it works

Tessera is a programmable protocol emulator. Three small engines share 24 pins, a 32-bit timebase and
8 event lines. A host (a Raspberry Pi Pico 2 on the demo board) loads programs and configuration over SPI;
the engines then speak wire protocols on the pins. No protocol is hard-wired:

- **When** bits move: `WAITT` waits for an absolute time, so edges land on an exact clock grid.
- **How** bits look on the wire: a line coder driven by a 16-bit table (NRZ, NRZI, Manchester,
  differential Manchester, biphase-mark, Miller) with programmable bit stuffing (USB, HDLC, CAN).
- **Whether** bits are intact: a CRC unit with any width (1-32), polynomial, init, reflection and xor-out.
- **What** bits mean: firmware in Tessera assembly (see `sdk/tessera/programs/` in the repo).

Shown in simulation (RTL and gate level, no silicon yet): UART, SPI host and target (modes 0-3),
I2C (reads, repeated START, clock stretching), JTAG, SWD, PS/2 device and host (with commands),
CAN 2.0A frames with arbitration and ACK, USB low/full-speed packets and 10BASE-T frames, sent
and received (logic level), CRC-5/8/15/16/32. Also WS2812 LEDs, DMX512,
1-Wire, DALI and NEC infrared (DALI and NEC at 1/20 time scale in RTL and gate level).

Host SPI (v2): mode 0, SCK at most clk/8 (7.5 MHz), MSB first, 40-bit frames: `{rw, addr[6:0]}` then
32 data bits (rw = 1 for write; on a read the chip returns data on MISO). During the command byte MISO
carries a status byte: per engine {TX FIFO space, RX FIFO data}, then `01`; a FIFO push or pop only
happens if that byte allowed it. Full ISA and register map: `docs/isa.md`.

## How to test

1. Reset, read ID (0x00): expect 0x54455331. Read CAPS (0x0B): 3 engines.
2. Load `uart/tx.tas` (repo: `sdk/tessera/programs/`) into engine 0 (IMEM_ADDR = 0, then IMEM_DATA per word).
3. Configure engine 0: PINCFG out/set base = 9 (uo[1]), counts 1; SHIFTCFG OUT shift right; PINMASK bit 9.
4. Enable and restart engine 0 (CTRL = 0x101), push bytes to its TX FIFO, watch 8N1 UART on uo[1].

Programs and configuration live in flip-flops and SRAM inside the design, so they are lost when the
project is deselected: reset and load them again after every reselection.

## External hardware

Raspberry Pi Pico 2 (or any SPI host) on ui[0] SCK, ui[1] CS_N, ui[2] MOSI, uo[0] MISO.
For protocol demos: CAN transceiver (SN65HVD230), RS-485 transceiver (MAX3485), RJ45 MagJack for 10BASE-T.
