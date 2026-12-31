# Logic-analyzer protocol check, 2026-12-31

Run: Vaaman FPGA via COM7, sigrok fx2lafw; analyzer 16 MS/s; captures in `C:\Users\sevak\tessera\fpga\vaaman\capture\reports\2026-12-31-60mhz-more\captures`.
Decoded with the SDK's independent decoders and device models (tessera.decode, tessera.devices) after putting each capture on the 60 MHz clock grid.

| Demo | Needs | Result | Detail |
|---|---|---|---|
| wiegand | optional: a door controller's D0/D1 inputs through a 5 V level shifter | PASS | controller model: facility, card, parity ok = (90, 49980, True), 26 pulses, errors [] |
