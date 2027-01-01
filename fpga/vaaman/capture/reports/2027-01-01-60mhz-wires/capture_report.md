# Eight more protocols on the pins

Vaaman V0.3 at 60 MHz, build `tessera_vaaman_60mhz_isa1_efdfd15_seed0.hex` (ISA v1); Windows bench PC, Pico 2 with `tessera-bridge 3.3`. Saleae Logic at 24 MS/s (HDMI-CEC and Morse 4 MS/s), `run.py --no-trigger`.
No device was on the wires: this shows what the chip sends, checked by device models and decoders that share nothing with the
programs. HDMI-CEC was captured again after its driver was changed to queue one byte ahead (last table, and the `.vcd` here).

Run: Vaaman FPGA via COM7, sigrok fx2lafw; analyzer 24 MS/s; captures in `C:\Users\sevak\reg31\capw`.
Decoded with the SDK's independent decoders and device models (tessera.decode, tessera.devices) after putting each capture on the 60 MHz clock grid.

| Demo | Needs | Result | Detail |
|---|---|---|---|
| jtag | jumper uo[2] to ui[6]: TDO then repeats TDI, so the sampling of TDO is checked too | PASS | TAP model on the capture: instruction 0x2, its 8-bit register 0xa6, ends in RTI; TDO read back 0xa6 |
| swd | a 4.7 kOhm pull-up to 3.3 V on uio[0] | PASS | target model on the capture: ['jtag-to-swd', ('r', 0, 731911287)]; with no target the host read ACK 7 (7 = nobody) |
| onewire | a 4.7 kOhm pull-up to 3.3 V on uio[0] | PASS | device model on the capture: 1 reset, [('rom', 204), ('func', 68)]; presence seen: False (nobody there) |
| microwire | analyzer only | PASS | 93C46 model on the capture: writes enabled True, word 5 = 0xbeef, the other 63 untouched |
| usb_pd | logic levels only: a real CC line needs a driver | PASS | 64 preamble bits, SOP, 61212c91010ac8d00200, CRC right, EOP True |
| spdif | analyzer only | PASS | 319 samples in order, 1 block start(s), parity or framing errors 0 |

Run: Vaaman FPGA via COM7, sigrok fx2lafw; analyzer 4 MS/s; captures in `C:\Users\sevak\reg31\capw`.
Decoded with the SDK's independent decoders and device models (tessera.decode, tessera.devices) after putting each capture on the 60 MHz clock grid.

| Demo | Needs | Result | Detail |
|---|---|---|---|
| hdmi_cec | a 4.7 kOhm pull-up to 3.3 V on uio[0] | PASS | follower model on the capture: ['4f:36'], timing errors [] |
| morse | analyzer only | PASS | read 'SOS 73'; every length within 0.0008 of a dot |

Run: Vaaman FPGA via COM7, sigrok fx2lafw; analyzer 4 MS/s; captures in `C:\Users\sevak\reg31\capw`.
Decoded with the SDK's independent decoders and device models (tessera.decode, tessera.devices) after putting each capture on the 60 MHz clock grid.

| Demo | Needs | Result | Detail |
|---|---|---|---|
| hdmi_cec | a 4.7 kOhm pull-up to 3.3 V on uio[0] | PASS | follower model on the capture: ['4f:36'], timing errors [] |
