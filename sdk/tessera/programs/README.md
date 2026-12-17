# Protocol programs

Tessera assembly (`.tas`), assembled by `tessera.asm` (`tessera asm <file> -D NAME=value`). Constants such as `BIT` are passed as
defines (`assemble_file(path, BIT=20)`, or `-D BIT=20` on the command line). Each program's header lists the
configuration it needs.

| Program | Protocol | Tested |
|---|---|---|
| `uart/tx.tas` | UART 8N1 transmit, exact bit grid | RTL |
| `uart/rx.tas` | UART 8N1 receive | RTL |
| `spi/host.tas` | SPI host, modes 0 and 2 (`CPOL`), full duplex | RTL, GL (mode 0); RTL + model (mode 2) |
| `spi/host_cpha1.tas` | SPI host, modes 1 and 3 (`CPOL`) | RTL + model |
| `crc/crc_bytes.tas` | any CRC over host bytes | RTL (4 catalogue CRCs) |
| `line/stream.tas` | any line coding / stuffing from config | RTL, GL (6 codings, USB and CAN stuffing) |
| `rx/frame_rx.tas` | receive any coding (clock recovery, destuffing) | RTL, GL (NRZI, Manchester, NRZ at ±0.5% clock error) |
| `i2c/host_write.tas` | I2C host write, open drain, absolute-time SCL (`H` = clocks per half bit: 300 = 100 kHz, 75 = 400 kHz) | RTL (100 and 400 kHz, modelled target); GL ran on the earlier version |
| `can/arbitrate.tas` | CAN bitwise arbitration on a wired-AND bus | RTL, GL (two engines) |

Next: I2C read and clock stretching, full CAN frame (arbitration + stuffing together), USB and 10BASE-T framing.
