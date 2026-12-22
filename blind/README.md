# Eight protocols picked by a public random number

The question of this competition is whether a chip can run protocols it was not designed for. So we do not
choose them. This page was committed before the draw.

## Rules

1. **The pool** ([pool.txt](pool.txt)) is not our choice either. It is every decoder in sigrok
   (libsigrokdecode 0.5.3) that reads raw wires, without two groups: the 18 protocols Tessera already runs
   (am230x, can, dali, dmx512, i2c, i2s, ir_nec, jtag, mdio, miller, onewire_link, ps2, rgb_led_ws281x, spi, swd,
   uart, usb_signalling, wiegand) and the 11 that measure a signal and are not protocols (counter, graycode,
   guess_bitrate, jitter, ook, parallel, pwm, seven_segment, signature, stepper_motor, timing). `ieee488`
   covers the same buses as `gpib` and `iec` and is left out. 29 remain.
2. **The draw**: [drand](https://drand.love) mainnet round **6749796**, due 22 Dec 2026 07:35:00 UTC. Its
   `randomness` goes into [`draw.py`](draw.py), which sorts the pool by SHA-256(randomness + name) and takes the
   first eight.
3. **All eight get written**, on the chip as it is: no change in `src/` since commit `bd39b2a`, whose layout and
   gate-level tests have passed. Allowed: programs, line-coder tables, CRC settings, drivers, device models, tests.
4. **sigrok is the judge**, not us: the pins of the chip's Verilog are recorded and sigrok's own decoder must
   read back exactly what was sent. Each protocol also gets a run with one deliberate mistake, which the
   same check must refuse.
5. What fails is written down like what passes.

## The draw

drand round 6749796, read from api.drand.sh and drand.cloudflare.com (the value is the SHA-256 of the round's
signature, checked):

```
randomness 1914257574177a61762c0227cb7605545d83f00c1d82644a930181587152d506
```

It picks `spdif`, `aud`, `morse`, `ac97`, `microwire`, `usb_power_delivery`, `iec` and `cec`.

## Result: 8 of 8

Level: RTL (the chip's Verilog in Verilator, at the real speed of each protocol). Not run at gate level or on the
FPGA. The programs were written on 22 December, the day of the draw.

| Protocol | Used for | What ran, and what sigrok read back | Instructions |
|---|---|---|---|
| **S/PDIF** | digital audio | a chip that plays a tone from its own memory: two blocks of stereo samples, every preamble, channel status and parity bit | 73 |
| **AUD** | Renesas debug trace | eight branch addresses in 1, 2, 4 and 8 nibbles; the trace clock never pauses | 40 |
| **Morse** | radio | "CQ DE TESSERA 73 = TEST?"; every pulse within 0.1 % of 1, 3 or 7 units | 35 |
| **AC'97** | PC sound chips | register writes and reads and two audio channels with a codec that brings its own 12.288 MHz clock | 42 on three engines |
| **Microwire** | small EEPROMs | write, wait while busy and read back a 93C46 | 32 |
| **USB Power Delivery** | USB-C chargers | offer 5 V 3 A and 9 V 2 A, request, accept, ready; sigrok also checks each CRC-32 | 58 |
| **Commodore IEC** | C64 disk drives | a command sent to drive 8 while drive 9 listens, with the end-of-message handshake | 39 |
| **HDMI-CEC** | TVs and players | a message that is acknowledged, a broadcast, and one that nobody answers | 51 |

Each also ran with one line of its program changed, and the same check refused all eight.

AC'97 is the tightest: 4.88 clocks per bit. The codec model measured 17 ns of set-up and 33 ns of hold (it needs 10
and 10), also with its clock 0.1 % fast or slow.

The runs found four mistakes in the first drafts, all in programs: Morse's first element was 1 ms short, the
Commodore clock pin was never switched to output and ATN was let go too early, and the AC'97 reader lost bits.

Limits: S/PDIF is exactly 48 kHz only with a 61.44 MHz chip clock (46.875 kHz at 60 MHz). USB Power
Delivery, CEC and the Commodore bus need the right voltages outside the chip.

## Added after the draw: USB Power Delivery both ways

The program from the draw only sends. [`usbpd/port.tas`](../sdk/tessera/programs/usbpd/port.tas) is a whole port in one
engine (180 instructions, again with no change in `src/`). [`test_usbpd_port.py`](test_usbpd_port.py) puts an outside
charger on the wire, with its own coding, CRC and timers. Level: RTL.

| Check | Result |
|---|---|
| Agree on 9 V: offer, request, accept, power ready | pass; sigrok reads all eight messages with no warning |
| Time from the end of a message to our acknowledgement | 27 us (allowed: 25 to 195) |
| Charger's bit rate off | pass from -20 % to +20 % (the standard asks for 10 %), also with 10 of the 64 preamble bits left |
| No acknowledgement comes back | sends four times in all, then tells the host |
| Damaged and cut-off messages | ignored; the charger's repeat is taken |
| Longest message (7 objects) while the host is away | acknowledged and kept |
| Three broken versions of the program | refused |

Not covered: Hard Reset, messages to the cable (SOP' and SOP''), and the analog side. The CC wire works at about 1 V, so
a real charger needs a small level circuit between it and the chip.

## Run it

```
blind/build.sh                                   # needs Verilator
cd blind && PYTHONPATH=../sdk pytest             # needs sigrok-cli; about 4 minutes
```

[`rtl.py`](rtl.py) puts the Verilog behind the SDK, so any driver runs on it at about a million clocks a second.
[`parts.py`](parts.py) holds the outside ends: codec, EEPROM, disk drive, TV, charger. The programs are in
[`sdk/tessera/programs/`](../sdk/tessera/programs/), the drivers in
[`drawn.py`](../sdk/tessera/protocols/drawn.py).
