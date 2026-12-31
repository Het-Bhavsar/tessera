# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""10BASE-T frames from the network port of a real Linux computer into the chip, then both ways at once.

    python eth_recv.py --port /dev/ttyACM0 --mhz 60 --far user@computer --iface eth0
    python eth_recv.py --model                          # chip model + a PHY model

The computer as in eth_send.py (ssh, python3, tcpdump, ethtool, sudo without a password).

Wires: those of eth_send.py (the chip's link pulses keep the link up), and a MAX3485 module as line receiver:
  jack P1 - A, jack P2 - B, 100 ohm between A and B
  RO - pin 9 (ui[4]), VCC - 3.3 V, GND, DE and RE - GND, DI stays open
  With these wires the signal arrives upside down and rests high: EthRx(inverted=True), the default.
  Swap A and B and it arrives the right way up: --not-inverted, nothing else changes. Which one the
  bench is wired for is worth checking first: the wrong one decodes every frame into the same wrong
  bytes rather than failing outright (29 Dec 2026).

Checks, then writes eth_recv_report.md:
  receive        random frames of 60 to 1514 bytes: the first 64 bytes, the length and the checksum of each
  both ways      full duplex: the same while engine 1 sends frames, which the computer has to get byte for byte
  wrong checksum on the model only: a computer's network port always sends the right one
The chip holds one frame until the host has read it, and the host is slow (about 10 ms). So the computer sends the
next frame when the last one has been read (or after 1 s), and its own traffic on this port is off during the test.
A lost or damaged frame is a FAIL. The report says how many there were."""

import argparse
import base64
import random
import subprocess
import sys
import time
import zlib

from eth_send import KIND, SRC, TD, Linux, ssh_cmd
from smoke import check, clear, report, results
from tessera import Tessera, TesseraError
from tessera.protocols import EthRx, EthTx
from tessera.regs import ui

RD, THEIRS = ui(4), 0x88B6                  # their EtherType differs from ours: tcpdump sees both directions
FRAME = '''
import random
def frame(k):
    r = random.Random(k)
    n = r.choice((60, 61, 64, 128, 512, 1514, r.randint(60, 1514)))
    return b"\\xff" * 6 + b"\\x02\\0\\0\\0\\0\\x02\\x88\\xb6" + k.to_bytes(4, "big") + bytes(r.getrandbits(8) for _ in range(n - 18))
'''
SENDER = FRAME + '''
import socket, sys
s = socket.socket(socket.AF_PACKET, socket.SOCK_RAW)
s.bind((sys.argv[1], 0))
for line in sys.stdin:                      # the number of the frame to send now
    s.send(frame(int(line)))
'''
exec(FRAME)


class Tally:
    """What the chip received, against what was sent."""

    def __init__(self):
        self.good, self.damaged, self.wrong, self.other, self.log = {}, [], [], 0, []

    def add(self, r):
        self.log.append((time.time(), r["fcs_ok"], r["ethertype"], int.from_bytes(r["head"][14:18], "big"), r["length"]))
        if not r["fcs_ok"]:
            self.damaged.append(r)
        elif r["ethertype"] != THEIRS:
            self.other += 1                 # the computer's own traffic
        else:
            k = int.from_bytes(r["head"][14:18], "big")
            f = frame(k)  # noqa: F821
            whole = f + zlib.crc32(f).to_bytes(4, "little")
            if (r["head"], r["length"]) == (whole[:64], len(whole)):
                self.good[k] = self.good.get(k, 0) + 1
            else:
                self.wrong.append(r)

    def check(self, name, ks):
        lost = [k for k in ks if k not in self.good]
        twice = sum(n - 1 for n in self.good.values())
        check(name, not (lost or twice or self.damaged or self.wrong),
              f"{len(ks) - len(lost)} of {len(ks)} right, {len(self.damaged)} with a checksum error, {len(self.wrong)} wrong "
              f"with a good checksum, {twice} twice; {self.other} frames of the computer's own")
        for k in lost[:8]:                  # what arrived around a lost frame
            at = next((i for i, x in enumerate(self.log) if x[1] and x[2] == THEIRS and x[3] > k), len(self.log))
            near = self.log[max(0, at - 3):at + 1]
            print(f"    lost {k}; around it:", [f"{1000 * (x[0] - near[0][0]):.1f} ms " + (str(x[3]) if x[2] == THEIRS else f"type {x[2]:04x}")
                                                + f" {x[4]} bytes" + ("" if x[1] else " BAD") for x in near])
        for r in self.damaged[:5]:
            print("    damaged:", r["length"], "bytes,", r["head"][:24].hex())


def read(dev, tries):
    """The next frame, or None. The first word alone, so that a timeout never cuts a frame in two."""
    try:
        first = dev.drain(0, 1, tries=tries)
    except TesseraError as e:
        if "timeout" not in str(e):
            raise
        return None
    return EthRx.unpack(first + dev.drain(0, EthRx.WORDS + 1, tries=100_000))


def board(a):
    dev, far = Tessera.serial(a.port, clock_hz=60_000_000, spi_hz=7_500_000), Linux(a.far, a.iface)

    def own_traffic(on):
        far.sh(f"sudo nmcli device set {a.iface} managed {'yes' if on else 'no'} || true; "
               f"sudo sysctl -q net.ipv6.conf.{a.iface}.disable_ipv6={int(not on)}; sudo ip link set {a.iface} up")

    def state():
        """Link changes the kernel has logged, and when the computer was started."""
        return far.sh(f"sudo dmesg | grep '{a.iface}: Link is' || true").splitlines(), far.sh("uptime -s").strip()

    def failed():
        """Frames the computer's own port says it did not send properly."""
        return int(far.sh(f"cat /sys/class/net/{a.iface}/statistics/tx_errors"))

    def phase(name, first, n, tx=None):
        tally, sent, ks = Tally(), [], range(first, first + n)
        errors = failed()
        code = base64.b64encode(SENDER.encode()).decode()
        ssh = subprocess.Popen(ssh_cmd(a.far, f"sudo python3 -c \"import base64; exec(base64.b64decode('{code}'))\" {a.iface}"),
                               stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        rng, shown = random.Random(first), time.time()
        for k in ks:
            ssh.stdin.write(b"%d\n" % k)
            ssh.stdin.flush()
            if tx:                          # somewhere in this time the other frame comes in
                sent.append(tx.send(b"\xff" * 6, SRC, KIND, len(sent).to_bytes(4, "big")
                                    + bytes(rng.getrandbits(8) for _ in range(rng.randint(42, 102)))))
            end, seen = time.time() + (5 if k == first else 1), len(tally.log)
            while len(tally.log) == seen and time.time() < end:
                if (r := read(dev, 200)):
                    tally.add(r)
                elif ssh.poll() is not None:
                    raise RuntimeError("the sender on the computer failed: " + ssh.stderr.read().decode()[-300:])
            if time.time() > shown + 20:
                shown = time.time()
                print(f"    {name}: {len(tally.good)} right of {k - first + 1}, {len(tally.damaged)} damaged", flush=True)
        ssh.stdin.close()
        ssh.wait(10)
        tally.check(name, ks)
        print(f"    {name}: the computer's port counted {failed() - errors} failed transmissions", flush=True)
        return sent
    try:
        own_traffic(False)
        clear(dev, 0, 1, 2)
        tx = EthTx(dev, 1, TD)
        EthRx(dev, 0, RD, inverted=a.inverted)
        tx.send(b"\xff" * 6, SRC, KIND, b"link")
        if not check("link", far.carrier(True)):
            return
        before = state()
        phase("receive", 0, a.frames)
        after = state()
        check("the link never dropped, the computer never restarted", before == after, f"up since {after[1]}")
        far.sh(f"sudo ethtool -s {a.iface} speed 10 duplex full autoneg off")
        time.sleep(3)
        tx.send(b"\xff" * 6, SRC, KIND, b"link")
        if not check("link, full duplex", far.carrier(True)):
            return
        time.sleep(1)
        before, sent = state(), []
        got, bad = far.during(lambda: sent.extend(phase("both ways: receive", a.frames, a.frames, tx)))
        check("both ways: send", got == sent and not bad,
              f"{sum(x == y for x, y in zip(got, sent))} of {len(sent)} right, {len(got)} received, {bad} CRC errors")
        after = state()
        check("both ways: no link drop, no restart", before == after, f"up since {after[1]}")
    finally:
        own_traffic(True)
        far.close()
        clear(dev, 0, 1, 2)


def model():
    from tessera.bench import Bench, attach_model
    from tessera.devices import EthPhy
    dev, bench, tally = Tessera(), Bench(), Tally()
    attach_model(bench, dev.model)
    bench.net("rd", RD, push_pull=True)
    phy = bench.add(EthPhy("rd", inverted=True))
    EthRx(dev, 0, RD, inverted=True)
    ks = range(4)
    for k in ks:
        phy.send(frame(k))  # noqa: F821
        tally.add(read(dev, 100_000))
    tally.check("receive", ks)
    phy.send(frame(9), corrupt=True)  # noqa: F821
    check("wrong checksum", not read(dev, 100_000)["fcs_ok"], "noticed")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--far", metavar="USER@HOST", help="the computer at the other end of the cable")
    ap.add_argument("--iface", default="eth0")
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--not-inverted", dest="inverted", action="store_false",
                    help="the line arrives the right way up (A and B of the receiver swapped)")
    ap.add_argument("--mhz", type=float, default=60.0)
    ap.add_argument("--frames", type=int, default=2000, help="for each of the two parts")
    ap.add_argument("--report", default="eth_recv_report.md")
    a = ap.parse_args()
    if not a.model and not (a.port and a.far):
        ap.error("give --port and --far, or --model")
    if a.mhz != 60:
        ap.error("10BASE-T needs a 60 MHz clock (3 clocks per chip)")
    try:
        model() if a.model else board(a)
    except Exception as e:                      # a lost link still leaves a report
        check("run", False, f"{type(e).__name__}: {e}")
    report(a.report, "10BASE-T from a real network port into the chip")
    return 0 if all(ok for _, ok, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main())
