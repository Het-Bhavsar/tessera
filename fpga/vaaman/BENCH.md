# Bench troubleshooting

Symptoms that have cost real time on this board, what caused them, and what to do. Every row here
happened at least once; several happened in five separate sessions because nothing was written down.

**The rule this file exists to enforce:** before concluding "the hardware is broken", rule out the four
rows in the first table. Three of the worst wrong diagnoses in this project's history were a stale
process, an unloaded bitstream, or a script that never opened its port.

## Check these first

| Symptom | Cause | Fix |
|---|---|---|
| Every register reads `ffffffff` | The FPGA has no bitstream. It is lost on every power cycle and reboot | `sudo vaaman-ctl -i /home/vicharak/tessera_vaaman_60mhz_isa1_efdfd15_seed0.hex` on the Vaaman, then re-check ID |
| `PermissionError(13)`, "Access is denied", "could not open port", `SerialException` | Another process holds the Pico's serial port. Usually an orphaned python or ssh from a killed run | Kill it, then retry. **Only one process may hold the port at a time** |
| A test reports no signal / no carrier but counts **zero** errors and zero packets | The script never transmitted — it failed to open the port, or died before its first check. A zero count is not evidence of a wiring fault | Confirm the port opened and the first check printed before believing any result |
| `smoke.py` fails one `engine N echo` with `0x0`, every other check passes | A word the previous script left in that engine's RX FIFO: a restart clears registers, not FIFOs. It was engine 0 after `identify_fm0`, engine 1 after `smoke.py --jumper` (31 Dec 2026) | Fixed: `smoke.py` now empties the FIFOs before the echo. In a new script, call `clear()` before the first check |
| An Ethernet test prints nothing at all when started over ssh on the Windows PC | `ssh.exe` started from inside an ssh session there does not return, and the script waits for it (31 Dec 2026) | Start it in the desktop session: a scheduled task made with `schtasks /create ... /it`, then `schtasks /run`. After killing a hung run, check that its wrapper script did not go on to the next step and take COM7 |
| A CP2102 test at 460,800 baud or more is short by exactly 448 bytes | The adapter's Windows driver hands the first bytes over late, in order; nothing is lost (31 Dec 2026) | Fixed in `uart.py`: read again for what is missing. Do the same in a new script |
| Register reads work but a protocol does nothing | Engines are stopped or hold a previous program | Each check should stop and clear its engines first; `smoke.py` does |

A good sanity check in one line: ID must read `54455331` ("TES1") and VERSION `00000006` (ISA v1).
Scratch should round-trip `deadbeef` and the timebase should advance. If ID is right, the bitstream is
loaded and the host link works, and the problem is further out.

## Logic-analyzer part tests (`capture/run.py`)

Every row below was found on 31 Dec 2026, the first time `demos_more.py` was run on the board.

| Symptom | Cause | Fix |
|---|---|---|
| `IndexError: list index out of range` out of `la.py read_vcd()` | sigrok-cli wrote a 4-byte VCD containing only `#-1`: it captured nothing and still exited 0. Not a parser bug | Below. `la.py` now says so in a sentence instead of raising `IndexError` |
| A demo captures nothing, run after run, while another demo on another pin captures fine | The analyzer clip is not on the pin `capture/wiring.json` names. Six of the eight entries were wrong on 31 Dec | Measure it, do not trust the file: drive one pin high at a time from engine 0 (`pincfg(out_base=0, out_count=16)`, `mask` = that pin, program `set x, <bits>` / `mov pins, x`), let go of the port, and take a free-running `sigrok-cli` capture to see which channel followed. Then correct `wiring.json` |
| A channel reads a level the pull-ups cannot explain, e.g. `uio[0]` low | Same cause: it is not that pin. A clip on nothing sits **high** and follows nothing | As above |
| The capture is empty although the pin certainly moves | **An FX2 analyzer has no sample memory: it streams, and it stops.** While it waits for a trigger it is sampling the whole time. On this PC it stopped after anywhere from 0.03 s to 16 s, variable run to run and worse the longer the session ran. `la.arm()` used to wait a fixed 1.0 s before the protocol started, so the first edge usually arrived after the analyzer had given up | Keep the wait short: `--la-settle` (default 0.25 s) and `--slack`, which shorten the pre-trigger wait and the capture after it. `--retries` (default 2) re-takes a capture the analyzer failed to deliver. Raise it to 10 on a bad day |
| A capture decodes as a short piece of the right thing: `wiegand` gave 5 pulses of 26, right at the start, parity wrong | The analyzer stopped streaming part way. The samples are true, there are just not enough of them. **This looks exactly like a chip fault and is not one** | `run.py` now says how much of the capture arrived and retries a short one. A capture that arrived whole and decoded wrongly is never retried: that is a result |
| A chip count is a little short: `new_line_coding` gave 116 chips of 128 at 16 MS/s | Analyzer resolution, not the chip. That demo sends 6 clocks per chip = 10 Mchip/s; 16 MS/s is 1.6 samples per chip, under Nyquist | Use 24 MS/s for anything faster than about 4 Mchip/s, and read a chip count near the resolution floor with suspicion |
| `bridge: 'D e n t' -> 'E timeout'` on the board, while the same test passes on the model | The read gave up before the data could arrive. `D e n t` means n words from engine e within t polls (all hex), and the default of `100 * n + 100` polls lasts only a few ms over USB. `identify_fm0` waited that long for a 128 ms frame | Work out how long the frame takes at the board's own rate, then pass `drain` a larger `tries`. The n in the command also says which read failed |
| The analyzer never delivers one particular demo at 16 or 24 MS/s, however often it retries | It stops before the trigger edge comes. On 31 Dec it delivered 40 to 85 ms at 24 MS/s | `--no-trigger --la-settle 0.12 --slack 0.03`: records from the start and starts the signal early. `usb_low_speed` and `live_reprogram` pass this way |
| "No devices found" from `run.py` while a capture is open elsewhere | The analyzer is one process at a time, like COM7 | Never run a free-running `sigrok-cli` and a demo together |

Rate to use on this PC: **24 MS/s only when the symbol rate needs it** (the six line codes at 8
clocks per chip; `uart_3M`; `new_line_coding`), **16 MS/s for everything else** — MIDI, LIN, Modbus,
I2S, Wiegand, MDIO and `identify_fm0` are all a microsecond or more per symbol, and 16 MS/s streams far
longer before it stops. A faster analyzer would retire this whole table.

## The logic analyzer

| Symptom | Cause | Fix |
|---|---|---|
| A demo reads the wrong pin, or a channel that should move sits flat | **The Saleae ribbon is labelled 1-8; sigrok names the same wires D0-D7.** Wire N is D(N-1), so the clip on wire 6 is D5, not D6 (found 31 Dec 2026) | Count from 0 in `wiring.json`. Confirm by driving one pin and seeing which channel follows: never assume the map |
| `the analyzer did not deliver the capture` on every attempt | The wait between arming sigrok and the protocol starting is too short. At `--la-settle 0.05` it times out every time; 0.25 s and up fire reliably (measured 31 Dec 2026) | Use the default 0.25 s or more. `--rate 4e6 --la-settle 0.5` captured first time where 0.05 s failed 11 times running |
| A capture arrives but ends early | A streaming USB analyzer does stop early, and the capture then holds only part of the run. A protocol that finished inside it still decodes | `finish()` records how short it was; the detail line says so. Not an error by itself |
| A capture decodes wrongly, with a plausible-looking partial result | A truncated capture decoded faithfully: `wiegand` once read "5 pulses, parity wrong" from 23 ms of the 180 ms asked for | Check the capture length before believing a protocol fault |
| `No devices found` | Either a stray process holds the analyzer, or it has dropped off USB (it did on 31 Dec and came back on a replug) | Kill any `sigrok-cli`; otherwise unplug and replug it. **One process on the analyzer at a time**, as with the serial port |

## Ethernet part tests

| Symptom | Cause | Fix |
|---|---|---|
| The script hangs forever, no checks printed | `subprocess.run(["ssh", …], capture_output=True)` with console stdin: ssh's password prompt goes into a pipe nobody reads and it waits for an answer that cannot be seen or given | Fixed 29 Dec: `ssh_cmd()` passes `-T -o BatchMode=yes -o ConnectTimeout=10`, callers pass `stdin=DEVNULL`, and `sh()` reports ssh's stderr instead of hiding it behind `check=True` |
| It works from a shell but not from the script | Same cause: from a shell the prompt is visible, so you answer it without noticing | As above. If ssh has no key for the host it must now fail fast and say so |
| `stdin=DEVNULL` "makes it worse" | It does not: it turns a silent stall into an instant failure. The reason was being swallowed, not created | Read the stderr the script now reports |
| The far end sits at 10 Mb/s half duplex after a run | A killed run never reaches `far.close()`, which is what restores autonegotiation | `sudo ethtool -s eth0 autoneg on` on the far end, or finish a run cleanly |
| Every frame fails its checksum, and the damaged frames share a bit-identical 8-byte head | Receive polarity is wrong. A real signal fault scatters damage; a polarity error damages every frame identically at the head | Add or drop `--not-inverted`. See [WIRING.md](WIRING.md) |
| The chip as an IP station answers nothing, link is up | The MAX3485 rests high on a quiet line; the decoder was set for a line that rests low (31 Dec 2026) | `IpEcho(rest_high=True)`, as `eth_ping.py` does |
| Receive fails wholesale after rework | The P2/P3 jack resistors shorting (found 29 Dec) | Check those two resistors first |

### Preconditions for `eth_send.py` and `eth_recv.py`

The far end is the **Vaaman's own Linux port**, reached over **WiFi** at `vicharak@192.168.29.51`.
There is no `vaaman` DNS name. The host running the script needs:

- **passwordless, non-interactive ssh** to that address: a key with **no passphrase**, and on Windows a
  private key whose ACL is owner-only. A passphrase-protected key makes `BatchMode` fail silently
- `tcpdump`, `ethtool`, `python3` and **sudo without a password** on the far end
- **another way in than the port under test** — the port is forced to 10 Mb/s half duplex for the test

This precondition is why the 23 Dec runs passed and the 29 Dec ones did not: on 23 Dec the script ran
from the Mac, where the key, config and `known_hosts` were already set up. Moving to another host moved
the script away from its unstated requirement.

## After a power cycle

1. Load the bitstream (above). Registers read `ffffffff` until you do.
2. Check ID = `54455331`, VERSION = `00000006`.
3. `sudo ip link set eth0 up` on the Vaaman if an Ethernet test is next.
4. Run `bringup/smoke.py --port <port> --mhz 60`. 12 of 12 with no jumper fitted, 14 of 14 with it.

Measured clock on the board: 59.832 MHz and 59.707 MHz on two runs — both within 1 % of 60 MHz.

## Which build

The 60 MHz build passes on the board. Commit `85d05cd` says 60 MHz fails with Fmax 53.6 MHz and that
48 MHz passes: that was main `c773eff`, **before** `3cababf`. Since `3cababf`, 60 MHz closes on ten of
ten placement seeds (+0.826 to +1.469 ns setup, Fmax 63.1–65.8 MHz). Both statements are true of their
own commit. Use the 60 MHz bitstream; the 48 MHz one is the fallback if timing is ever suspect.

## Open board questions

- A long stress run stopped after about 16 minutes and 860,324 words with no error, and the chip was then
  found reset. Wiring suspected, **not confirmed**. A full 30 minutes passed on 31 Dec with no reset
- Ethernet both ways at once: 2 to 5 damaged frames of 12,000 in each of three runs, all cut short, all
  caught by the checksum. The computer's own `tx_errors` counter moved by the same number in the run
  that recorded it, and 24,000 long frames in `eth_duplex.py` came through whole. Most likely the
  computer's failed sends; a different computer on the far end would settle it
- The quad host link has never run on any hardware
