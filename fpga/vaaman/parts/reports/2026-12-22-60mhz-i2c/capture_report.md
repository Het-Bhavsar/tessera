# Logic-analyzer protocol check, 2026-12-22

Setup: Vaaman V0.3, 60 MHz build of commit efdfd15 (ISA v1; placement seed 0: Efinity Fmax 63.902 MHz, setup +1.018 ns,
hold +0.307 ns), Pico 2 with `tessera-bridge 3.1`. 4.7 kOhm from `uio[0]` (SDA, pin 31) and from `uio[1]` (SCL, pin 35)
to 3.3 V, no I2C part on the bus.

Analyzer 24 MS/s on both lines. Three runs, all the same.

Run: Vaaman FPGA via the Pico 2 bridge, sigrok fx2lafw; analyzer 24 MS/s.
Decoded with the SDK's independent decoders and device models (tessera.decode, tessera.devices) after putting each capture on the 60 MHz clock grid.

| Demo | Needs | Result | Detail |
|---|---|---|---|
| i2c_400k | 4.7 kOhm pull-ups to 3.3 V on uio[0] SDA and uio[1] SCL; a target at --i2c-addr (e.g. a 24C02 EEPROM at 0x50) to see ACKs | PASS | address byte 0xa0, ACKs on the wire [False, False, False], engine saw [False, False, False] |
| mdio_write | a 4.7 kOhm pull-up to 3.3 V on uio[0] (the same one I2C needs); optional: an Ethernet PHY | PASS | PHY model on the capture: [('w', 0, 4608), ('r', 2, 65535)]; read of register 2 returned nothing (no PHY) |
