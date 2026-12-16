# Protocol programs

Tessera assembly (`.tas`), assembled by `model/tas.py`. Constants such as `BIT` are prepended as
`.define` lines by the host (see `test/test_protocols.py`). Each program's header lists the
configuration it needs.

| Program | Protocol | Tested |
|---|---|---|
| `uart/tx.tas` | UART 8N1 transmit, exact bit grid | RTL |
| `uart/rx.tas` | UART 8N1 receive | RTL |
| `spi/host.tas` | SPI mode 0 host, full duplex | RTL |
| `crc/crc_bytes.tas` | any CRC over host bytes | RTL (4 catalogue CRCs) |
| `line/stream.tas` | any line coding / stuffing from config | RTL, GL (6 codings, USB and CAN stuffing) |
| `rx/frame_rx.tas` | receive any coding (clock recovery, destuffing) | RTL, GL (NRZI, Manchester, NRZ at ±0.5% clock error) |
| `i2c/host_write.tas` | I2C host write, open drain | RTL, GL (modelled target) |
| `can/arbitrate.tas` | CAN bitwise arbitration on a wired-AND bus | RTL, GL (two engines) |

Next: I2C read and clock stretching, full CAN frame (arbitration + stuffing together), USB and 10BASE-T framing.
