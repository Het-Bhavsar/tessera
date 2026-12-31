# 10BASE-T into a real network port

Setup: Vaaman at 60 MHz (ISA v1 build, RTL efdfd15, seed 0 - `src/` is unchanged since that commit).
TD+ = pin 32 (`uio[4]`), 47 ohm and 100 nF in series, to P3 of a HanRun HR911105A jack; TD- = pin 36
(`uio[5]`), 47 ohm, to P6. A straight cable to the network port of the Vaaman's own Linux computer
(RTL8211E transceiver, RK3399 MAC), set to 10 Mbit/s half duplex. The frames are taken with tcpdump,
the checksum errors are the MAC's own counter.

This is the first run on the cable and jack that Krupal refitted on 29 Dec, after finding and
clearing a short between the P2 and P3 resistors. The sending side is unaffected by that rework:
three runs, all clean, and a fourth of 12,000 frames while receiving at the same time (see
[eth_recv_report.md](eth_recv_report.md), check "both ways: send"). The receiving side was not
unaffected - the same rework left its two wires the other way round, which that report covers.

Runs on 29 Dec, all at 60 MHz:

| Frames | Report | Log |
|---|---|---|
| 20 | this file | [eth_send.log](eth_send.log) |
| 200 | [eth_send_report_200.md](eth_send_report_200.md) | [eth_send_200.log](eth_send_200.log) |
| 12,000, while receiving | [eth_recv_report.md](eth_recv_report.md) | [eth_recv.log](eth_recv.log) |

Before any of them, `eth_send.py` could not run at all on this PC: it stopped before its first check,
with nothing printed. `Linux.sh()` captured ssh's output, so the password prompt ssh fell back to
went into a pipe nobody reads while its stdin was still the console - ssh waited for an answer that
could not be seen or given. `ssh_cmd()` now passes `-T -o BatchMode=yes -o ConnectTimeout=10` and the
callers add `stdin=DEVNULL` and a timeout, so a question becomes an error instead of a stall. Checked
both ways with the ssh configuration out of reach (`-F NUL`): the old call hangs until killed at 25 s,
the new one returns in 0.38 s saying `Permission denied (publickey,password)`.

2026-12-29 19:58:36

| Check | Result | Detail |
|---|---|---|
| no signal, no link | PASS |  |
| link pulses bring the link up | PASS |  |
| frames arrive byte for byte | PASS | 20 of 20 right, 20 received, 0 CRC errors |
| the link stays up | PASS |  |
| the link is still up | PASS |  |
| a wrong checksum is refused | PASS | 2 sent, 0 delivered, 2 CRC errors |
| no pulses, link lost | PASS |  |
