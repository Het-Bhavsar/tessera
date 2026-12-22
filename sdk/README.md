# Tessera SDK

Everything a user of the chip needs, in pure Python (3.9+, no dependencies):

| Module | What it is |
|---|---|
| `tessera.asm` | Assembler and disassembler for Tessera assembly (`.tas`) |
| `tessera.engine_model` | Golden model of one engine, cycle-exact with `src/engine.v` (checked every clock by `test/test_lockstep.py`) |
| `tessera.chip_model` | Golden model of the whole chip: 3 engines, pin crossbar, open drain, sync stages, events, host registers. Matches the RTL clock for clock on 12 scenarios (`test/test_model_vs_rtl.py`) |
| `tessera.device` | `Tessera`: the host API. Same calls on the model and on hardware |
| `tessera.transport` | `ModelTransport` (simulated chip, default) and `SerialTransport` (a Pico 2 bridge, see below) |
| `tessera.protocols` | Drivers: `UartTx`, `UartRx`, `SpiHost` (modes 0-3), `SpiTarget` (modes 0-3), `I2cHost`, `I2cBus` (any transaction, reads, clock stretching), `JtagHost`, `SwdHost`, `Ps2Device`, `Ps2Host` (reads and sends commands), `CanTx` (with arbitration), `CanRx`, `UsbTx`, `UsbRx`, `EthTx`, `EthRx`, `Ws2812`, `DmxTx`, `DmxRx`, `OneWire`, `Dali`, `NecTx`, `NecRx`, `Crc` (presets), `LineTx` / `LineRx` (any line coding, stuffing, CRC tap), `SpdifTone`, `AudTrace`, `MorseKeyer`, `Ac97Controller`, `Microwire`, `UsbPd`, `UsbPdPort`, `IecController`, `CecInitiator`, `BugHunter`, `TwinHunter` (with `SpiHands`, `UartHands`, `LineHands`, `SpiRamModel`), `EdgeBurst`, `LineListener` |
| `tessera.frames` | Compiles a packet into a program (for links too fast to stream over the host SPI) |
| `tessera.bench`, `tessera.devices` | A board model (wires, pull-ups, wired-AND nets) and models of the far end: I2C target, SPI host, JTAG TAP, SW-DP, PS/2 keyboard (takes commands), CAN node, USB host, 10BASE-T PHY, WS2812 chain, DMX receiver, 1-Wire device (DS18B20-like), DALI gear, IR receiver and NEC remote. The same objects run beside the Python model and beside the Verilog in cocotb |
| `tessera.regs` | Register map, line-code tables, CRC presets, config-word builders |
| `tessera.decode` | Independent reference decoders written from the specifications (UART, SPI, I2C, PS/2, CAN, USB, 10BASE-T, CRC, stuffing) used to check the chip, never the chip's own encoder |
| `tessera.sim` | Simulation helpers: pin recorder with VCD export, wires, UART source, I2C target |
| `tessera/programs/` | Protocol firmware in Tessera assembly |

## Install and try

```sh
pip install -e sdk            # from the repo root
tessera --version
tessera programs              # list the bundled programs
tessera asm uart/tx.tas -D BIT=20 --list
tessera demo uart --text hello --vcd uart.vcd
tessera demo spi --mode 3
tessera demo i2c --hz 100000
tessera demo crc              # six catalogue CRCs on "123456789"
python sdk/examples/new_line_code.py    # a line coding the chip was not built for, as a table
```

## Use

```python
from tessera import Tessera
from tessera.protocols import UartTx, SpiHost, I2cHost
from tessera.regs import uo, ui, uio

dev = Tessera()                                   # simulated chip at 60 MHz
UartTx(dev, eng=0, tx=uo(1), baud=115_200).write(b"hello")
spi = SpiHost(dev, eng=1, mosi=uo(2), sck=uo(3), miso=ui(4), hz=3_750_000, mode=3)
i2c = I2cHost(dev, eng=2, sda=uio(0), scl=uio(1), hz=400_000)
```

A new protocol is a program plus configuration. Here the line coding is one the chip has no
name for, written as a table:

```python
from tessera.regs import lccfg, line_table, shiftcfg
from tessera.sim import Recorder

# each bit becomes two chips: 1 = high then low, 0 = low then high
MY_CODE = (line_table({(p, b): ([1, 0] if b else [0, 1]) for p in (0, 1) for b in (0, 1)}), 2, 0)

dev = Tessera()
rec = Recorder(dev.model, {"line": uo(3)})        # record the pin, to look at it afterwards
dev.load(0, "line/stream.tas")                    # a bundled program, your own .tas text, or a path
dev.configure(0, shift=shiftcfg(out_right=1, autopull=1, pull_th=32),
              lc=lccfg(MY_CODE, uo(3)), lcdiv=16, mask=1 << uo(3))
dev.push(0, 0xA5)
dev.start(1 << 0)
dev.wait(32 * 2 * 16 + 100)                       # 32 bits, 2 chips each, 16 clocks per chip
rec.write_vcd("line.vcd")                         # open in GTKWave or Surfer
```

Every block on this page is run by the test suite (`tests/test_tooling.py`), so it cannot go stale.

## Data in the engine's memory

```python
dev.load_data(0, 128, b"hello")     # bytes from word 128 of engine 0; refused if it overlaps the program
dev.link({0: 1})                    # engine 0's results become engine 1's input, with no host
```

In programs: `ld x, [y + 64]`, `stb [x++], isr`, `st cfg.lcdiv, x`. Ready-made: `I2cEeprom`, `SpiFlash`,
`AutoRateRx` and `StandaloneLogger` in `tessera.protocols`. All need chip VERSION 6 or later.

## Hardware

`Tessera.serial("/dev/ttyACM0")` talks to a Raspberry Pi Pico 2 running the bridge firmware in
[`host/pico2-bridge`](../host/pico2-bridge/README.md). The bridge turns lines on USB serial
(`W aa dddddddd`, `R aa`, `B`, `P`, `D`, `S`, `Q`) into the chip's host SPI, on one lane or four,
and does the FIFO flow control itself. It needs `pip install pyserial`.

What is checked: the bridge's command handler is built for the PC and run against the chip model
through this SDK (`tests/test_bridge_e2e.py`, in CI), and the firmware builds for the RP2350.
On hardware: the one-lane link ran against the Vaaman FPGA at 48 MHz on 21 Dec 2026 (`fpga/vaaman/bringup/reports`).
The four-lane link has not run on hardware, and no chip exists yet.

## Limits that matter

- Each register access costs ~344 chip clocks over host SPI v2 at SCK = clk/8
  (`ModelTransport(access_clocks=344)` models this); a push or pop is one access, flow-controlled by the
  status byte that comes back in the same frame (v1 needed a STATUS read too: ~1,400 clocks per word). The TX FIFO is 2 deep, so a host cannot keep a fast line coder fed for long frames:
  `LineTx` sends 3 words per frame at most at high chip rates. Streaming needs firmware that
  generates the data on the engine.
- `SpiHost` half period is 3-16 clocks (up to 10 MHz SCK at 60 MHz). `SpiTarget` follows an
  outside SCK up to 2.5 MHz (3 clocks of input synchronizer per edge) and holds 2 reply bytes.
- At 400 kHz the host cannot feed `I2cBus` one command per byte, so SCL pauses (held low)
  between bytes; inside a byte the timing is exact. At 100 kHz there are no pauses.
- Switching an engine to another protocol needs no reset: create the new driver on it. That
  stops the engine, flushes its FIFOs and line buffers (`dev.flush(mask)` does only that) and
  loads the new program, while the other engines keep running.
- The RX FIFO is 16 words on engine 0 and 4 on engines 1-2; `UsbRx` and `EthRx` need engine 0.
  `UsbRx` receives whole packets (up to 64 data bytes; keep reading while
  the packet arrives). `EthRx(..., whole=True)` receives whole frames after `dev.set_quad()` (quad
  host link, ~104 clocks per access); plain `EthRx` reports each frame's first 64 bytes, its length
  and the FCS check, on either link.

## Tests

```sh
cd sdk && python -m pytest tests -q     # about three minutes
```
