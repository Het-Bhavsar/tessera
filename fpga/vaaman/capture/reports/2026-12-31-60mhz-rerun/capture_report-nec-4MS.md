# Logic-analyzer protocol check, 2026-12-31

Run: Vaaman FPGA via COM7, sigrok fx2lafw; analyzer 4 MS/s; captures in `C:\Users\sevak\reg31\cap4`.
Decoded with the SDK's independent decoders and device models (tessera.decode, tessera.devices) after putting each capture on the 60 MHz clock grid.

| Demo | Needs | Result | Detail |
|---|---|---|---|
| nec_ir | optional: an IR LED (with transistor) on uo[1] | PASS | IR receiver model: [(1, 254, True)], carrier 37.71-38.12 kHz, errors [] |
