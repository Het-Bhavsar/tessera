# Logic-analyzer protocol check, 2026-12-31

Run: Vaaman FPGA via COM7, sigrok fx2lafw; analyzer 24 MS/s; captures in `C:\Users\sevak\reg31\cap_s0.12`.
Decoded with the SDK's independent decoders and device models (tessera.decode, tessera.devices) after putting each capture on the 60 MHz clock grid.

| Demo | Needs | Result | Detail |
|---|---|---|---|
| usb_low_speed | logic level only: no USB transceiver; D+ on uo[5], D- on uo[4] at low speed | PASS | packets [('SETUP', True), ('DATA0', True)], EOP bits [2.0, 2.0] |
| live_reprogram | analyzer only | PASS | engine 1 SPI mode 0, UART, new line coding, SPI mode 3: [True, True, True, True], reloads 4.51/3.47/3.13/3.69 ms; meanwhile engine 0 sent 1074 UART bytes (in order True, spacing within 3 clocks), engine 2 429 LED frames (in order True, spacing within 3 clocks) [2 capture attempts] |
