# Logic-analyzer protocol check, 2026-12-31

Run: Vaaman FPGA via COM7, sigrok fx2lafw; analyzer 4 MS/s; captures in `C:\Users\sevak\reg31\cap_dmx`.
Decoded with the SDK's independent decoders and device models (tessera.decode, tessera.devices) after putting each capture on the 60 MHz clock grid.

| Demo | Needs | Result | Detail |
|---|---|---|---|
| dmx512 | optional: an RS-485 transceiver and a DMX fixture | PASS | receiver model: [(0, b'\xff\x00\x80@\x01')], errors [] |
