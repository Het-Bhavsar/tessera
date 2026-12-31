# Logic-analyzer protocol check, 2026-12-31

Run: Vaaman FPGA via COM7, sigrok fx2lafw; analyzer 24 MS/s; captures in `C:\Users\sevak\reg31\cap24`.
Decoded with the SDK's independent decoders and device models (tessera.decode, tessera.devices) after putting each capture on the 60 MHz clock grid.

| Demo | Needs | Result | Detail |
|---|---|---|---|
| uart_3M | analyzer only | PASS | decoded b'Tessera on FPGA\x00\xffU\xaa'; 95 edges inside frames, worst 0.05 bit off the bit grid (analyzer resolution 0.12 bit) |
| uart_115200 | analyzer only | PASS | decoded b'Hello, Jane Street' (bit = 521 clocks) |
| ws2812 | optional: a WS2812 strip on uo[1] (5 V strips usually read 3.3 V data; keep the wire short) | PASS | LED model latched [[(255, 0, 0), (0, 255, 0), (0, 0, 255), (16, 32, 64)]], timing errors [] [3 capture attempts] |
| dmx512 | optional: an RS-485 transceiver and a DMX fixture | FAIL | RuntimeError: the analyzer did not deliver the capture: sigrok-cli recorded no samples at all, so the trigger never fired or the analyzer stopped streaming before it did. Check the pin really moves and that the channel is the one wiring.json names (fpga/vaaman/BENCH.md), and try a lower --rate [5 capture attempts] |
| usb_low_speed | logic level only: no USB transceiver; D+ on uo[5], D- on uo[4] at low speed | FAIL | RuntimeError: the analyzer did not deliver the capture: sigrok-cli recorded no samples at all, so the trigger never fired or the analyzer stopped streaming before it did. Check the pin really moves and that the channel is the one wiring.json names (fpga/vaaman/BENCH.md), and try a lower --rate [5 capture attempts] |
| live_reprogram | analyzer only | FAIL | RuntimeError: the analyzer did not deliver the capture: sigrok-cli recorded no samples at all, so the trigger never fired or the analyzer stopped streaming before it did. Check the pin really moves and that the channel is the one wiring.json names (fpga/vaaman/BENCH.md), and try a lower --rate [5 capture attempts] |
