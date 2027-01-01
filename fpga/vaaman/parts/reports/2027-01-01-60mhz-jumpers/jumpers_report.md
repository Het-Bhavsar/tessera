# What the chip answers and receives, over jumpers

Vaaman V0.3 at 60 MHz, build `tessera_vaaman_60mhz_isa1_efdfd15_seed0.hex` (ISA v1); Windows bench PC, Pico 2 with `tessera-bridge 3.3`. `jumpers.py --port COM7 --mhz 60`. Jumpers 5-11, 6-12, 24-14, 13-25 and
4.7 kOhm on pin 31. Both ends are our own engines.

The first run lost 8 of 300 USB packets, always the same ones, and the chip model lost them too: when a packet's last
bits are ones, the frame can end with no bit left over, and `usb/rx.tas` then waited for the next packet. Fixed in the
program (no RTL change); this is the run after the fix. Found on the way: `UsbTx` left the CRC out of a data packet with no data.

2027-01-01 14:41:21

| Check | Result | Detail |
|---|---|---|
| SPI flash: ID | PASS | ef4010 |
| SPI flash: reads | PASS | 200 of 200 reads of 1 to 16 bytes right |
| USB low speed, received | PASS | 1000 of 1000 packets right (tokens, data, handshakes) |
| USB full speed, received | PASS | 1000 of 1000 packets right (tokens, data, handshakes) |
| LIN, frames published | PASS | 50 of 50 frames heard right on the wire |
| LIN, answers of a second engine | PASS | 50 of 50 answers right, same open-drain wire |
| Modbus RTU, requests heard back | PASS | 100 of 100 right with their CRC |
| Modbus RTU, answers | PASS | 100 of 100 right; every fourth had one CRC bit wrong and was seen as bad |
| DALI, queries answered | PASS | 30 of 30 answers right |
| DALI, no answer | PASS | reported as None |
| DHT22 | PASS | 50 of 50 readings right |
