# Real parts on the board

Tests that put the chip against hardware that is not ours: USB-serial adapters, CAN transceivers, a
network port, an EEPROM, ESP32 boards. Each one records its own report in `reports/<date>-<mhz>-<name>/`.

Preconditions are listed per test below, because missing one does not look like a missing precondition:
it looks like a hardware fault. See [../BENCH.md](../BENCH.md) before concluding anything is broken, and
[../WIRING.md](../WIRING.md) for what is wired today and which pins clash.

## What you need for all of them

- The board brought up first: `../bringup/smoke.py --port <port> --mhz 60` passing.
- The bitstream loaded. **It is lost on every power cycle** — registers read `ffffffff` until you reload it.
- ISA v1 (VERSION `00000006`) for `usb_mouse.py`, `twin.py`, `unknown_wire.py` and `hunt.py`.
- **One process on the Pico's serial port at a time.** An orphaned python from a killed run locks the
  port, and the next test fails in a way that imitates broken wiring.
- Some tests need a logic analyzer (`--la fx2lafw`); channel map in [../capture/wiring.json](../capture/wiring.json).

## The tests

| Test | Parts | Preconditions beyond the above | Status |
|---|---|---|---|
| `uart.py` | CP2102 USB-serial adapter | adapter on its own port. RXD pin 18, TXD pin 29, GND pin 27. **The pin 5 → 29 jumper must come off** (it shares pin 29) | 15/15 at 48 and 60 MHz; ISA v1 build 15/15 on 31 Dec |
| `can.py` | two SN65HVD230 transceivers | CANH/CANL pair between the modules. **Conflicts with the Ethernet wiring on pin 36** | 22/22 at 48 and 60 MHz, and on 2 Jan on the ISA v1 build (`--la-rate 12000000 --no-trigger --retries 12`); arbitration with ACK fails above 250 kbit/s on the weak pull-up |
| `i2c.py` | 24C02 EEPROM, or the Pico's own I2C block | **4.7 kΩ pull-ups to 3.3 V** on pin 31 (SDA) and pin 35 (SCL). Bridge 3.2 or later | pass 22 Dec; needs the 7-clock wait after every SCL rise (firmware) |
| `spi.py` | none | four jumpers: pins 5-11, 6-12, 24-14, 13-25. Both ends are our own engines | 9/9 on 1 Jan: modes 0 to 3, both ways |
| `jumpers.py` | none | the four jumpers of `spi.py` and 4.7 kΩ on `uio[0]`. Both ends are our own engines | 11/11 on 1 Jan: SPI flash, USB, LIN, Modbus, DALI, DHT22 |
| `hunt.py` | none, or a 24C02 | 4.7 kΩ pull-ups on the same two pins | ran 22 Dec without parts and with the Pico; `--eeprom` not yet |
| `eth_send.py` | HanRun HR911105A jack, 2 × 47 Ω, 100 nF | **passwordless non-interactive ssh to the far end, sudo without a password, another way in than the port under test.** See below | 7/7 on 23, 29 and 31 Dec |
| `eth_recv.py` | the above plus a MAX3485 as line receiver, 100 Ω across A/B | as `eth_send.py`. Polarity: `--not-inverted` matches the 29 Dec rework | 7/7 on 31 Dec: 12,000 of 12,000 one way, and both ways. Until then 2 to 5 damaged both ways: [our script's fault](reports/2026-12-31-60mhz-ethernet/eth_recv_report.md) |
| `eth_duplex.py` | as `eth_recv.py` | as `eth_recv.py` | receiving long frames while the chip sends in four ways: 0 of 24,000 damaged, 31 Dec |
| `eth_ping.py` | as `eth_recv.py` | receiver the right way up (`--not-inverted` wiring) | 10/10 on 31 Dec: 1,400 of 1,400 pings, ARP, UDP echo |
| `loopback.py` | none | one jumper, pins 5-11 (`--jumper-in 5`) | 17/17 on 31 Dec: receives DMX512, NEC, MIDI, unknown bit rates and ten line codes |
| `usb_mouse.py` | a cut-open USB cable, 2 × 33 Ω, 1.5 kΩ, 1 kΩ | **take the I2C pull-ups off `uio[0]` and `uio[1]` first** | not yet run on the board |
| `twin.py` | two ESP32 (WROOM-32) with `meter/meter.ino` | board A FIRMWARE 2, board B FIRMWARE 1; GND of both on pin 27 | not yet run on the board |
| `unknown_wire.py` | two ESP32 with `wire_device/wire_device.ino`, Arduino core 3.x | board B CONTROLLER 1; GND on pins 21 and 22. Chosen to avoid the UART, I2C and Ethernet pins, so its wires can stay | not yet run on the board |

Every script also runs with `--model` (chip model, no hardware) or `--verilog`, which is what CI uses.
Run that form first when a script has been changed: it separates a script bug from a board problem.

## The Ethernet far end

The Ethernet tests use a second computer as the other end of the wire, and by default that is **the
Vaaman's own Linux side** — the same board, reached over WiFi at `vicharak@192.168.29.51`. There is no
`vaaman` DNS name.

The host that runs the script needs:

- **ssh that works without a prompt**: a key with **no passphrase**. A passphrase-protected key makes
  `BatchMode` fail silently, which used to hang the script forever.
- On Windows, the private key's ACL must be **owner-only**: remove `BUILTIN\Administrators` and
  `NT AUTHORITY\SYSTEM` or OpenSSH refuses the key.
- The scripts ssh to the **raw address**, not to an alias, so an ssh config entry must match the
  address given on the command line.
- `tcpdump`, `ethtool`, `python3`, and **sudo without a password** on the far end.
- **A route in that is not the port under test**: the port is forced to 10 Mb/s half duplex during the
  test and restored afterwards. A killed run leaves it at 10 Mb/s half duplex.

This is why the 23 Dec runs passed and the 29 Dec attempts did not. On 23 Dec the script ran from the
Mac, where the key and `known_hosts` were already in place; the requirement was real but invisible.
Nothing about the board or the wiring had changed.

## Writing a report

Each script writes `<name>_report.md` next to its results. Commit it to
`reports/<date>-<mhz>-<name>/`: these are the FPGA-level evidence the write-up cites, and
`docs/verification.md` links them. Keep a failed run's log too when it taught something — the 29 Dec
wrong-polarity run is kept as `eth_recv_inverted.log` for exactly that reason.
