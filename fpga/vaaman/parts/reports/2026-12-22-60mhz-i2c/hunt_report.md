# Bug hunt, Vaaman at 60 MHz

Setup: Vaaman V0.3, 60 MHz build of commit efdfd15 (ISA v1; placement seed 0: Efinity Fmax 63.902 MHz, setup +1.018 ns,
hold +0.307 ns), Pico 2 with `tessera-bridge 3.1`. 4.7 kOhm from `uio[0]` (SDA, pin 31) and from `uio[1]` (SCL, pin 35)
to 3.3 V, no I2C part on the bus.

| Check | Result | Detail |
|---|---|---|
| chip has data memory and links | pass | {'id': 'TES1', 'version': 6, 'engines': 3, 'program_words': 256, 'rx_fifo_words': 16, 'status_byte': True, 'rx_fifo_words_others': 4, 'quad_link': True} |
| a good memory raises no alarm | pass | nothing found |
| planted: reads repeat one byte | pass | 1 cases, 81 replays: [('read', 0, 2)], expected 178, read 195 |
| planted: the pointer byte is also stored as data | pass | 1 cases, 83 replays: [('read', 2, 3)], expected 48, read 4 |
| planted: odd addresses are taken as even | pass | 1 cases, 81 replays: [('write', 9, b'\x00'), ('read on', 1)], expected 42, read 59 |

`hunt.py --mhz 60`, three runs in a row, all the same. Before the fix below the first check failed every time.

## The memory program and a slow SCL edge

One engine as I2C host (`i2c/host.tas`) and one as the memory (`emulate/i2c_eeprom.tas`): 200 times 4 random bytes
written and read back.

| SCL | Speed | Before the fix | After it |
|---|---|---|---|
| open drain, 4.7 kOhm (normal I2C) | 100 kHz | 10 of 200 right | 200 of 200 |
| open drain, 4.7 kOhm (normal I2C) | 400 kHz | 4 of 200 right | 200 of 200 |
| driven both ways, for comparison | 100 and 400 kHz | 200 of 200 each | 200 of 200 each |

The chip samples the line every clock. SCL takes 170-250 ns to rise, and in 1,237 of 4,000 rises it read low again 2 or 3
clocks after the first high; falling edges: 0 of 4,000. The memory took that as one more SCL pulse. It now waits
7 clocks after every rise before it looks again. The bounce is still there, and no longer matters.
