# Tessera on the Vicharak Vaaman (Efinix Trion T120)

Same RTL as the chip, with `TESSERA_FPGA` defined: program memories become 256-word block RAMs
instead of the IHP SRAM macro. Everything else (engines, coder, decoder, CRC, host SPI) is identical.

## Efinity project

1. New project, device: the Vaaman's Trion part (check the board docs), top module `tessera_vaaman_top`.
2. Add `fpga/vaaman/tessera_vaaman_top.v` and every file in `src/` except `sram_bb.v`.
3. Verilog define: `TESSERA_FPGA`.
4. Interface Designer:
   - PLL: board oscillator → 60 MHz output named `clk`; lock signal → `pll_locked`.
   - `ui_in[7:0]`: GPIO inputs. `uo_out[7:0]`: GPIO outputs.
   - `uio[7:0]`: GPIO **inout**; connect IN → `uio_in[i]`, OUT → `uio_out[i]`, OE → `uio_oe[i]`.
   - `btn_rst_n`: a push button (active low).
5. Timing constraint: `create_clock -period 16.667 [get_ports clk]`.

## Pin plan (fill from the Vaaman schematic — TODO, Krupal)

| Signal | Pico 2 / device | Vaaman header pin | Trion ball |
|---|---|---|---|
| ui[0] SCK | Pico GP (SPI SCK) | TODO | TODO |
| ui[1] CS_N | Pico GP (SPI CS) | TODO | TODO |
| ui[2] MOSI | Pico GP (SPI TX) | TODO | TODO |
| uo[0] MISO | Pico GP (SPI RX) | TODO | TODO |
| ui[3..7], uo[1..7], uio[0..7] | protocol lanes (UART, SPI, I2C, CAN/RS-485 transceivers) | TODO | TODO |

Use 3.3 V I/O banks. Pull-ups for I2C (4.7 kΩ) go on the board, not in the FPGA.

## First bring-up

1. Pico 2 reads ID (0x00) = 0x54455331 and CAPS (0x0B) = 0x803 (256-word memory, 3 engines).
2. Load `sdk/tessera/programs/uart/tx.tas` (BIT = 521 for 115200 baud at 60 MHz) and watch uo[1] with the
   logic analyzer / CP2102.
3. Then SPI loopback, I2C to a real sensor, CAN between two transceivers, and RX at real baud rates.
