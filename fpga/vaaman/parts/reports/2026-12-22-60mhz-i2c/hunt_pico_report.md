# Bug hunt in a separate device, Vaaman at 60 MHz

Setup: as in [i2c_report.md](i2c_report.md), with `tessera-bridge 3.3`. The Pico 2 plays the memory on its own I2C block and
clock, good or with one fault planted (`host/pico2-bridge/i2c_mem.c`). Nothing tells the chip which.
`hunt.py --mhz 60 --pico`, three runs, all the same. "Pass" for a fault means: the Python version of that memory, given
the reported steps, returns exactly the wrong byte the chip reported, and with any one step left out it does not fail.

| Check | Result | Detail |
|---|---|---|
| chip has data memory and links | pass | {'id': 'TES1', 'version': 6, 'engines': 3, 'program_words': 256, 'rx_fifo_words': 16, 'status_byte': True, 'rx_fifo_words_others': 4, 'quad_link': True} |
| a good memory raises no alarm | pass | nothing found |
| Pico: Sold as a part without a page limit, but writes wrap inside 8 bytes. | pass | 1 cases, 79 replays: [('write', 7, b'\x00'), ('read on', 1)], expected 75, read 195 |
| Pico: The pointer does not advance after the third byte of one read. | pass | 1 cases, 83 replays: [('read', 0, 4)], expected 48, read 161 |
| Pico: Every fifth write in a row, with no read in between, stores nothing. | pass | 11 cases, 100 replays: [('write', 13, b'\x00'), ('read', 12, 3)], expected 0, read 127 |
| Pico: Bit 6 of address 9 reads 0 when the byte before it holds bit 6 = 1. | pass | 1 cases, 121 replays: [('write', 6, b'x\x1bov'), ('write', 4, b'\x00\x00\x00'), ('read on', 3)], expected 118, read 54 |
