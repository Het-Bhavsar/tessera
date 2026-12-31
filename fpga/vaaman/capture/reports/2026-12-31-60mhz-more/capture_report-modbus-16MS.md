# Logic-analyzer protocol check, 2026-12-31

Run: Vaaman FPGA via COM7, sigrok fx2lafw; analyzer 16 MS/s; captures in `C:\Users\sevak\tessera\fpga\vaaman\capture\reports\2026-12-31-60mhz-more\captures`.
Decoded with the SDK's independent decoders and device models (tessera.decode, tessera.devices) after putting each capture on the 60 MHz clock grid.

| Demo | Needs | Result | Detail |
|---|---|---|---|
| modbus_request | optional: an RS-485 transceiver (DI = uo[1]); the analyzer on DI is enough | PASS | server model: requests ['1103006b0003'], frames with a wrong CRC 0 (the CRC bytes come from the chip's CRC unit) [4 capture attempts] |
