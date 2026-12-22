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
