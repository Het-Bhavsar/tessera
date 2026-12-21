# UART with a CP2102 adapter

2026-12-21 21:35:17

| Check | Result | Detail |
|---|---|---|
| 115200 baud, chip to part | PASS | 4096 of 4096 bytes, 0 wrong (0 old bytes discarded before the start) |
| 115200 baud, part to chip | PASS | 4096 of 4096 bytes, 0 wrong |
| 115200 baud, parallel: engine 1 to part | PASS | 57568 counter bytes, 0 wrong |
| 115200 baud, parallel: part to engine 0 | PASS | 47680 of 47680 bytes, 0 wrong |
| 115200 baud, parallel: engine 2 LED frames | PASS | 2250 frames captured, in order with none missing: True, 0 timing errors |
| 460800 baud, chip to part | PASS | 4096 of 4096 bytes, 0 wrong (10 old bytes discarded before the start) |
| 460800 baud, part to chip | PASS | 4096 of 4096 bytes, 0 wrong |
| 460800 baud, parallel: engine 1 to part | PASS | 230784 counter bytes, 0 wrong |
| 460800 baud, parallel: part to engine 0 | PASS | 71936 of 71936 bytes, 0 wrong |
| 460800 baud, parallel: engine 2 LED frames | PASS | 2250 frames captured, in order with none missing: True, 0 timing errors |
| 921600 baud, chip to part | PASS | 4096 of 4096 bytes, 0 wrong (43 old bytes discarded before the start) |
| 921600 baud, part to chip | PASS | 4096 of 4096 bytes, 0 wrong |
| 921600 baud, parallel: engine 1 to part | PASS | 461824 counter bytes, 0 wrong |
| 921600 baud, parallel: part to engine 0 | PASS | 76928 of 76928 bytes, 0 wrong |
| 921600 baud, parallel: engine 2 LED frames | PASS | 2250 frames captured, in order with none missing: True, 0 timing errors |

Notes:

- 48 MHz build of main c773eff on the Vaaman, reloaded just before the run; `tessera-bridge 3.1`; CP2102 adapter
  on header pins 18, 27 and 29; analyzer 24 MS/s on `uo[6]` (0.25 s per speed; the 921600 capture is here).
- In the parallel rows the three engines run at the same time.
- Earlier runs the same evening had failures. Engine 2 did not run in some of them: the script restarted it without a flush,
  and bits left in the line coder blocked it (documented ISA behaviour, the model does the same). Fixed in the script.
- At 115200 baud the Mac at times read bytes the chip was not sending: in one trial 4,287 bytes for 1,024 sent, 661 of
  them within 50 ms and before the first was sent (the line carries at most 576 in that time). They were held
  in the adapter or its macOS driver. The script now reads until the line is quiet and reports what it discards; this run
  discarded 0 to 43 bytes, so a large batch has not been seen since the change.
- **Open:** once, at 921600 baud with only engine 1 sending, 64 bytes in a row (one USB packet, aligned to 64)
  arrived as zeros and the count went on in the right place. An earlier 921600 parallel run also failed, without its raw
  bytes saved. Not seen again in more than 14 million bytes; for 13.6 million of them engine 2 checked the
  same output inside the chip and found no error. The adapter side is suspected, not proven.
