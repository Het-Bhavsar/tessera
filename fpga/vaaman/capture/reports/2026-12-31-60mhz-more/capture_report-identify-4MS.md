# Logic-analyzer protocol check, 2026-12-31

Run: Vaaman FPGA via COM7, sigrok fx2lafw; analyzer 4 MS/s; captures in `C:\Users\sevak\idfm0_cap`.
Decoded with the SDK's independent decoders and device models (tessera.decode, tessera.devices) after putting each capture on the 60 MHz clock grid.

| Demo | Needs | Result | Detail |
|---|---|---|---|
| identify_fm0 | a jumper from uo[1] (pin 5) to ui[3] (pin 29), or to the ui[N] of --jumper-in | PASS | chip's edge stamps: Biphase-space (FM0) (table 0x1313), 60000.0 clocks per chip, 63 bits read; analyzer capture: Biphase-space (FM0); second frame received with the found table: True |
