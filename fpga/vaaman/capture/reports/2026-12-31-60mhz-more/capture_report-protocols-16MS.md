# Logic-analyzer protocol check, 2026-12-31

Run: Vaaman FPGA via COM7, sigrok fx2lafw; analyzer 16 MS/s; captures in `C:\Users\sevak\tessera\fpga\vaaman\capture\reports\2026-12-31-60mhz-more\captures`.
Decoded with the SDK's independent decoders and device models (tessera.decode, tessera.devices) after putting each capture on the 60 MHz clock grid.

| Demo | Needs | Result | Detail |
|---|---|---|---|
| midi | analyzer only | PASS | messages [(144, 60, 100), (144, 64, 90)] at 31,250 baud (1920 clocks per bit) |
| lin_frame | optional: a LIN transceiver (TXD = uo[1]); the analyzer on TXD is enough | PASS | slave model: frames [(34, b'\xa5Z', True)], break 13.00 bit times, errors [] |
| modbus_request | optional: an RS-485 transceiver (DI = uo[1]); the analyzer on DI is enough | FAIL | RuntimeError: the analyzer did not deliver the capture: sigrok-cli recorded no samples at all, so the trigger never fired or the analyzer stopped streaming before it did. Check the pin really moves and that the channel is the one wiring.json names (fpga/vaaman/BENCH.md), and try a lower --rate [11 capture attempts] |
| i2s | analyzer only | PASS | DAC model: left ['0x80000001', '0x12345678', '0xdeadbeef'], right ['0x7ffffffe', '0x9abcdef0', '0xc0ffee'], 29,297 frames per second |
| mdio_write | a 4.7 kOhm pull-up to 3.3 V on uio[0] (the same one I2C needs); optional: an Ethernet PHY | SKIP | skipped: no analyzer channel for ['mdio'] in wiring.json |
| wiegand | optional: a door controller's D0/D1 inputs through a 5 V level shifter | PASS | controller model: facility, card, parity ok = (90, 49980, True), 26 pulses, errors [] |
