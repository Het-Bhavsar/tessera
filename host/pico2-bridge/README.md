# Pico 2 host bridge

Firmware for a Raspberry Pi Pico 2 (RP2350) that turns a USB serial line protocol into Tessera's
SPI register accesses. The SDK talks to it with `Tessera.serial("/dev/ttyACM0")`
(`sdk/tessera/transport.py: SerialTransport`).

**Evidence level:** the command handler runs in CI on a PC against a software model of the SPI
register port (`test_bridge.c`), and the firmware is built for the RP2350 in CI
(`.github/workflows/pico2-bridge.yaml`, artifact `tessera_bridge.uf2`). It has **not** run on
hardware yet (FPGA bring-up pending).

## Wiring (3.3 V)

| Pico 2 | Tessera (Vaaman FPGA or chip) |
|---|---|
| GP18 (SPI0 SCK) | ui[0] SCK |
| GP17 (CS, GPIO) | ui[1] CS_N |
| GP19 (SPI0 TX) | ui[2] MOSI |
| GP16 (SPI0 RX) | uo[0] MISO |
| GND | GND |
| GP21 (optional) | clk, 60 MHz, when built with `-DTESSERA_CLK_OUT=1` |

SPI mode 0 at 3 MHz; the chip samples SCK with its own clock and allows up to clk/16 (3.75 MHz).

## Commands

| Command | Reply | |
|---|---|---|
| `V` | `tessera-bridge 1` | version |
| `W aa vvvvvvvv` | `K` | register write |
| `R aa` | `vvvvvvvv` | register read |
| `B aa n v1 .. vn` | `K` | n writes to one address (program loading through IMEM_DATA) |
| `P e n v1 .. vn` | `K` | push n words into engine e's TX FIFO, waiting for space on the bridge |
| `D e n [tries]` | `v1 .. vn` | pop n words from engine e's RX FIFO, polling on the bridge |

`P` and `D` keep the 2-deep FIFOs fed at SPI speed instead of USB round-trip speed.

## Build

```
export PICO_SDK_PATH=~/pico-sdk          # pico-sdk 2.1 or later
cmake -S host/pico2-bridge -B build -DPICO_BOARD=pico2
cmake --build build
# copy build/tessera_bridge.uf2 to the Pico 2 in BOOTSEL mode
```
