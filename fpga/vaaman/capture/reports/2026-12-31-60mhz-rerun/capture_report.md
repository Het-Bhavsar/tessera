# The 21 Dec demos again, on the ISA v1 build, 31 Dec 2026

Vaaman V0.3 at 60 MHz, build `tessera_vaaman_60mhz_isa1_efdfd15_seed0.hex` (ISA v1); Windows bench PC, Pico 2 with `tessera-bridge 3.3`. Saleae Logic under sigrok's `fx2lafw`.

These passed on 21 Dec on the ISA v0 build. Seven of the thirteen could be repeated with the wires as they were:

| Demo | Result | Capture settings |
|---|---|---|
| `uart_3M`, `uart_115200`, `ws2812` | **PASS** | 24 MS/s |
| `dmx512`, `nec_ir` | **PASS** | 4 MS/s, `--la-settle 0.5` |
| `usb_low_speed`, `live_reprogram` | **PASS** | 24 MS/s, `--no-trigger --la-settle 0.12 --slack 0.03` |

Not repeated: `spi_mode0` to `spi_mode3`, `new_line_coding` and `three_at_once` need an analyzer clip on `uo[3]` (pin 24).

## What it took to capture the last two

With the usual trigger the analyzer delivered nothing for `usb_low_speed` and `live_reprogram`, at 16 and at 24 MS/s, in
up to 11 attempts. Recording from the start instead of waiting for a trigger showed why: at 24 MS/s this PC received
40 to 85 ms of samples and then nothing. The signal has to fall inside that window. Of four start delays tried, 0.02
and 0.05 s missed it, 0.08 s caught one demo and 0.12 s both. The failed attempts hold no or cut-short signals, never a wrong
decode. All the machine-written reports of the runs that passed are next to this file; the 24 MS/s one also lists the
three demos that failed to capture there.

## Channel map

[channel-map.log](channel-map.log): one pin toggled at a time, all eight channels counted. D0 `uo[1]`, D1 `uo[2]`,
D2 `uo[4]`, D3 `uo[5]`, D4 `uo[6]`, D5 `uio[0]`; D6 and D7 follow nothing. `wiring.json` says the same.
