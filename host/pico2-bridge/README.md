# Pico 2 host bridge

Firmware for a Raspberry Pi Pico 2 (RP2350) that turns a USB serial line protocol into Tessera's
SPI register accesses. The SDK talks to it with `Tessera.serial("/dev/ttyACM0")`
(`sdk/tessera/transport.py: SerialTransport`).

**Evidence level:** the command handler runs in CI on a PC against a software model of the SPI
register port (`test_bridge.c`), and the firmware is built for the RP2350 in CI
(`.github/workflows/pico2-bridge.yaml`, artifact `tessera_bridge.uf2`). Bridge 3 ran the bring-up
against the Vaaman FPGA on 21 Dec 2026, one lane, SCK up to 6 MHz
([report](../../fpga/vaaman/bringup/reports/2026-12-21-48mhz.md)). The GP20 change
below ran on the board the same day: reset wire connected, 60 of 60 protocol demo runs pass. Bridge 3.2
ran at 7.5 MHz on 22 Dec, its I2C commands too ([report](../../fpga/vaaman/parts/reports/2026-12-22-60mhz-i2c/i2c_report.md)).
Not yet run on hardware: the quad link.

## Wiring (3.3 V, bridge 3)

Since bridge 3 (20 Dec 2026) the link runs on a PIO state machine (`tessera_spi.pio`) instead of the
SPI block, so the same pins carry one lane or the quad host link (Tessera VERSION 5, `Q 1`).

| Pico 2 | Tessera (Vaaman FPGA or chip) | |
|---|---|---|
| GP10 | ui[0] SCK | |
| GP11 | ui[1] CS_N | |
| GP2 | ui[2] MOSI (lane 0) | |
| GP6 | uo[0] MISO (lane 0) | |
| GP3, GP4, GP5 | ui[5], ui[6], ui[7] (MOSI lanes 1-3) | quad only; inputs until `Q 1` |
| GP7, GP8, GP9 | uo[5], uo[6], uo[7] (MISO lanes 1-3) | quad only |
| GP20 (optional) | rst_n (Vaaman: `rst_n_pin`) | driven high since 21 Dec 2026; leave unwired with older builds, which leave it undriven and reset the chip on every frame |
| GND | GND | |
| GP16, GP17 (optional) | I2C SDA, SCL (Vaaman: uio[0], uio[1]) | the Pico as another I2C device, for `fpga/vaaman/parts/i2c.py`; 4.7 kOhm to 3.3 V on each; released until `T` or `C` |
| GP21 (optional) | clk, 60 MHz, when built with `-DTESSERA_CLK_OUT=1` | |

SCK 7.5 MHz in both modes (the chip allows up to clk/8); `S <hz>` sets a lower rate for long wires.
One lane: ~344 chip clocks per register access. Quad: ~104 (about 18.5 Mbit/s of FIFO words), enough
to stream whole 10BASE-T frames (`EthRx(..., whole=True)`).

## Commands

| Command | Reply | |
|---|---|---|
| `V` | `tessera-bridge 3.3` | version (3.3, 22 Dec 2026: `T` with a planted fault; 3.2, 22 Dec 2026: the I2C commands `T`, `M`, `C`; 3.1, 21 Dec 2026: fixes bit 0 sometimes read as 0 when USB traffic interrupted a frame) |
| `Q 0\|1` | `K` | quad host link off/on: writes HOSTCFG in the current mode, then switches lanes |
| `S hz` | `hz` | set the SPI clock (hex), returns the rate set |
| `W aa vvvvvvvv` | `K` | register write |
| `R aa` | `vvvvvvvv` | register read |
| `B aa n v1 .. vn` | `K` | n writes to one address (program loading through IMEM_DATA) |
| `P e n v1 .. vn` | `K` | push n words into engine e's TX FIFO, one frame per try |
| `D e n [tries]` | `v1 .. vn` | pop n words from engine e's RX FIFO, one frame per try |
| `T aa [f]` | `K` | the Pico plays a 256-byte I2C memory at address aa (first byte written = pointer); 0 = off. f = 1-4: with one planted fault (`i2c_mem.c`), for the bug hunter |
| `M off n` | bytes | that memory, read inside the Pico and not over I2C |
| `C hz aa r [b1 .. bn]` | `K` bytes | the Pico as I2C controller: write n bytes, then read r (10-400 kHz); `E i2c nack`, `E i2c timeout` |

`P` and `D` keep the 2-deep FIFOs fed at SPI speed instead of USB round-trip speed. Each try is a single
frame: the status byte the chip returns in that frame says whether the push or pop happened (host SPI
v2, `docs/isa.md`), so no STATUS reads are needed. A status byte without the `01` marker is reported as
`E no link`.

## Build

```
export PICO_SDK_PATH=~/pico-sdk          # pico-sdk 2.1 or later
cmake -S host/pico2-bridge -B build -DPICO_BOARD=pico2
cmake --build build
# copy build/tessera_bridge.uf2 to the Pico 2 in BOOTSEL mode
```
