# Blind test: you make up a device, the chip works it out

Somebody who does not work on the solver writes a device: its own line code, its own commands, one hidden bug. The chip is
told the first byte of a frame and nothing else. It has to find the line code and the speed, hear the commands, and cut the
bug down to the shortest sequence that shows it.

1. Copy [`example.py`](example.py) to a place **outside this repository** and change everything in it: `SYNC`, `CHIP`, `CODE`,
   the commands, the bug, the traffic. Do not show it to anyone.
2. `python3 hunt/blind/blind.py seal /path/secret.py` prints a fingerprint (SHA-256). Publish it first, for example as a comment
   on GitHub. Nobody can change the file afterwards without the fingerprint changing.
3. `blind/build.sh`, then `python3 hunt/blind/blind.py run /path/secret.py`. It runs on the chip's Verilog and writes
   `blind_report.md`. Once more with `--same`: two good devices, no alarm may come.
4. Publish the report **whatever it says**, then the secret file.

In `blind.py`, `solve` does the work. It gets the pins and the first byte. `judge` opens the secret only afterwards.

What we claim, so what a fair secret stays within (the script says so if it does not, and runs anyway):

- 2 to 4 chips per bit; the two patterns that can follow a bit differ; the wire rests low
- the first edge of a frame is in the first two chips; no message keeps the wire quiet for 7 chips
- the first byte contains 00, 01, 10 and 11, or it cannot show the whole code
- commands of 1 to 3 bytes, up to 8 kinds, told apart by length and first byte; answers of up to 3 bytes
- some command in the traffic ends in a byte of 0x80 or more: only then the last chip of a frame can be seen
- the bug shows with commands and values like those in the traffic, within about 25 steps, and a reset clears everything

A secret outside these limits is welcome too: it shows where the chip stops.
