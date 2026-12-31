# Logic-analyzer protocol check, 2026-12-31

Run: Vaaman FPGA via COM7, sigrok fx2lafw; analyzer 24 MS/s; captures in `C:\Users\sevak\tessera\fpga\vaaman\capture\reports\2026-12-31-60mhz-more\captures`.
Decoded with the SDK's independent decoders and device models (tessera.decode, tessera.devices) after putting each capture on the 60 MHz clock grid.

| Demo | Needs | Result | Detail |
|---|---|---|---|
| line_fm0 | analyzer only | PASS | Biphase-space (FM0), table 0x1313: 127 chips as the definition gives them, found at chip 0 of 127 |
| line_miller | analyzer only | PASS | Miller (delay code, MFM), table 0x2021: 125 chips as the definition gives them, found at chip 0 of 124 |
| line_biphase_mark | analyzer only | PASS | Biphase-mark (FM, FM1), table 0x3131: 126 chips as the definition gives them, found at chip 0 of 126 |
| line_diff_manchester | analyzer only | PASS | Differential Manchester, table 0x2323: 127 chips as the definition gives them, found at chip 0 of 126 [10 capture attempts] |
| line_pwm_quarter | analyzer only | PASS | Pulse width 1/4 and 3/4, table 0x7171: 253 chips as the definition gives them, found at chip 0 of 253 [2 capture attempts] |
| line_no_name_1537 | analyzer only | PASS | a coding with no textbook name, table 0x1537: 191 chips as the definition gives them, found at chip 0 of 191 |
