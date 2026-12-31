# A computer pings the chip

Vaaman V0.3 at 60 MHz, build `tessera_vaaman_60mhz_isa1_efdfd15_seed0.hex` (ISA v1); Windows bench PC, Pico 2 with `tessera-bridge 3.3`. Wires of `eth_recv.py`; the far end is the network port of the Vaaman's own Linux computer, 10 Mbit/s half duplex.
Engine 0 runs `eth/ip_echo.tas` and answers by itself: no command is sent to the chip during the test.

The first try answered 0 of 1,400 ([log](eth_ping_rest_low.log)). The MAX3485's output rests high on a quiet line, and the
station's decoder was set for a line that rests low, so it started half a bit off in every frame. The model does the same when
its line rests high. `IpEcho(rest_high=True)` sets the decoder's `align` bit; the program and the chip are unchanged.

2026-12-31 22:18:08

| Check | Result | Detail |
|---|---|---|
| link | PASS |  |
| ping, 56 bytes of data | PASS | 1000 of 1000 answered; min/avg/max/mdev 0.470/0.874/5.693/0.189 ms |
| ping, 0 bytes of data | PASS | 100 of 100 answered |
| ping, 18 bytes of data | PASS | 100 of 100 answered; min/avg/max/mdev 0.473/0.815/1.181/0.113 ms |
| ping, 200 bytes of data | PASS | 100 of 100 answered; min/avg/max/mdev 0.811/1.104/1.318/0.107 ms |
| ping, 250 bytes of data | PASS | 100 of 100 answered; min/avg/max/mdev 0.936/1.195/1.742/0.127 ms |
| the computer learned the chip's address by ARP | PASS | 192.168.77.66 lladdr 02:00:c0:a8:4d:42 REACHABLE |
| UDP echo | PASS | 11 datagrams of 0 to 250 bytes came back unchanged |
| an address nobody has stays silent | PASS | 192.168.77.67 |
| every frame from the chip had a right checksum | PASS | 0 CRC errors at the computer's port |
| no host needed | PASS | nothing waiting in engine 0's FIFOs |
