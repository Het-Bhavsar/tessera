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
| Register reads work but a protocol does nothing | Engines are stopped or hold a previous program | Each check should stop and clear its engines first; `smoke.py` does |

A good sanity check in one line: ID must read `54455331` ("TES1") and VERSION `00000006` (ISA v1).
Scratch should round-trip `deadbeef` and the timebase should advance. If ID is right, the bitstream is
loaded and the host link works, and the problem is further out.

## Ethernet part tests

| Symptom | Cause | Fix |
|---|---|---|
| The script hangs forever, no checks printed | `subprocess.run(["ssh", …], capture_output=True)` with console stdin: ssh's password prompt goes into a pipe nobody reads and it waits for an answer that cannot be seen or given | Fixed 29 Dec: `ssh_cmd()` passes `-T -o BatchMode=yes -o ConnectTimeout=10`, callers pass `stdin=DEVNULL`, and `sh()` reports ssh's stderr instead of hiding it behind `check=True` |
| It works from a shell but not from the script | Same cause: from a shell the prompt is visible, so you answer it without noticing | As above. If ssh has no key for the host it must now fail fast and say so |
| `stdin=DEVNULL` "makes it worse" | It does not: it turns a silent stall into an instant failure. The reason was being swallowed, not created | Read the stderr the script now reports |
| The far end sits at 10 Mb/s half duplex after a run | A killed run never reaches `far.close()`, which is what restores autonegotiation | `sudo ethtool -s eth0 autoneg on` on the far end, or finish a run cleanly |
| Every frame fails its checksum, and the damaged frames share a bit-identical 8-byte head | Receive polarity is wrong. A real signal fault scatters damage; a polarity error damages every frame identically at the head | Add or drop `--not-inverted`. See [WIRING.md](WIRING.md) |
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

- A 30-minute stress run stopped after about 16 minutes and 860,324 words with no error, and the chip
  was then found reset. Wiring suspected, **not confirmed**. The new power supply and the P2/P3 fix are
  both plausible causes; a re-run has not been done
- Full duplex Ethernet: 11,995 of 12,000, 5 damaged over about 10 minutes, each with a perfectly
  decoded header and only the FCS wrong, all 5 long (473–1,504 bytes) when about 39 % of frames sent
  are long. Half duplex gave 12,000 of 12,000. The chip's own transmitter is a **hypothesis, not a
  finding**: a Saleae capture of pin 9 during a long frame while the chip transmits would settle it
- The quad host link has never run on any hardware
