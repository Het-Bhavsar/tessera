# Logic-analyzer protocol check, 2026-12-31

Run: Vaaman FPGA via COM7, sigrok fx2lafw; analyzer 4 MS/s; captures in `C:\Users\sevak\tessera\fpga\vaaman\capture\captures`.
Decoded with the SDK's independent decoders and device models (tessera.decode, tessera.devices) after putting each capture on the 60 MHz clock grid.

| Demo | Needs | Result | Detail |
|---|---|---|---|
| mdio_write | a 4.7 kOhm pull-up to 3.3 V on uio[0] (the same one I2C needs); optional: an Ethernet PHY | PASS | PHY model on the capture: [('w', 0, 4608), ('r', 2, 65535)]; read of register 2 returned nothing (no PHY) |
