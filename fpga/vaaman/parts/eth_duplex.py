# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Why are a few received 10BASE-T frames damaged while the chip is sending? No new wires: only what engine 1 or 2
does during the reception changes.

    python eth_duplex.py --port COM7 --far user@computer --iface eth0 [--not-inverted]
    python eth_duplex.py --model              # only checks that the endless sender makes good frames

Wires: those of eth_recv.py. pins 6 and 24 (uo[2], uo[3]) must not be wired to anything.

The computer sends 1,514-byte frames. In turn (--kinds), full duplex, the same number of frames each:
  quiet    engine 1 sends link pulses only
  jack     engine 1 sends frames without a pause into the network jack
  spare    engine 1 sends link pulses, engine 2 sends the same endless frames to the two spare pins
  reload        the host loads engine 1 with a new frame during every reception, sent into the jack (as eth_recv.py)
  reload-spare  the same on engine 2 and the spare pins
The endless senders need no host, so quiet, jack and spare have the same traffic on the host link.
Damage in `jack` and `reload` alone points at the wiring around the jack; in the two `reload` ones, at the loading."""

import argparse
import base64
import os
import random
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "bringup")]

from eth_recv import RD, SENDER, Tally, frame, read  # noqa: E402
from eth_send import KIND, SRC, TD, Linux, ssh_cmd  # noqa: E402
from smoke import check, clear, report, results  # noqa: E402
from tessera import Tessera  # noqa: E402
from tessera.protocols import EthRx, EthTx  # noqa: E402
from tessera.regs import uo  # noqa: E402

SPARE = uo(2)


class EndlessTx(EthTx):
    """One frame over and over, 15 us apart, with no host."""

    @classmethod
    def program_text(cls, body, nlp_interval=960_000):
        text = super().program_text(body, nlp_interval)
        head, tail = text.rsplit("push block", 1)
        assert "nlp:" in tail
        return "again:\n" + head + "set t, 900\n waitt 0\n jmp again\n"

    def go(self):
        body = self.frame_bytes(b"\xff" * 6, SRC, KIND, bytes(range(60, 160)))
        self._run_program(self.program_text(body), self.regs(self.pin))


def model():
    from tessera.decode import eth_decode
    from tessera.sim import Recorder
    dev = Tessera()
    EndlessTx(dev, 2, SPARE).go()
    rec = Recorder(dev.model, {"p": SPARE, "n": SPARE + 1})
    dev.wait(40_000)
    rec.stop()
    frames = eth_decode(rec["p"], rec["n"])[0]
    whole = [f for f in frames if f["fcs_ok"]]
    check("endless sender", len(whole) >= 4 and len(frames) - len(whole) <= 2, f"{len(whole)} good frames of {len(frames)} in 40,000 clocks")


def board(a):
    dev, far = Tessera.serial(a.port, clock_hz=60_000_000, spi_hz=7_500_000), Linux(a.far, a.iface)
    long_ones = (k for k in range(10 ** 7) if len(frame(k)) == 1514)
    totals = {k: [0, 0, []] for k in a.kinds}
    rng = random.Random(1)

    def phase(kind, n):
        clear(dev, 0, 1, 2)
        pulses = EthTx(dev, 1, TD)
        EthRx(dev, 0, RD, inverted=a.inverted)
        pulses.send(b"\xff" * 6, SRC, KIND, b"link")
        if not far.carrier(True):
            raise RuntimeError("no link")
        time.sleep(1)
        if kind == "jack":
            EndlessTx(dev, 1, TD).go()
        elif kind == "spare":
            EndlessTx(dev, 2, SPARE).go()
        loader = {"reload": pulses, "reload-spare": EthTx(dev, 2, SPARE)}.get(kind) if "reload" in kind else None
        code = base64.b64encode(SENDER.encode()).decode()
        ssh = subprocess.Popen(ssh_cmd(a.far, f"sudo python3 -c \"import base64; exec(base64.b64decode('{code}'))\" {a.iface}"),
                               stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        tally = Tally()
        for j in range(n):
            ssh.stdin.write(b"%d\n" % next(long_ones))
            ssh.stdin.flush()
            if loader:
                loader.send(b"\xff" * 6, SRC, KIND, rng.randbytes(rng.randint(46, 106)))
            end, seen = time.time() + (5 if j == 0 else 1), len(tally.log)
            while len(tally.log) == seen and time.time() < end:
                if (r := read(dev, 200)):
                    tally.add(r)
                elif ssh.poll() is not None:
                    raise RuntimeError("the sender on the computer failed: " + ssh.stderr.read().decode()[-300:])
        ssh.stdin.close()
        ssh.wait(10)
        t = totals[kind]
        t[0] += n
        t[1] += n - len(tally.good)
        t[2] += [r["length"] for r in tally.damaged]
        print(f"    {kind}: {n - len(tally.good)} of {n} not right; so far {t[1]} of {t[0]}", flush=True)
    try:
        far.sh(f"sudo nmcli device set {a.iface} managed no || true; "
               f"sudo sysctl -q net.ipv6.conf.{a.iface}.disable_ipv6=1; sudo ip link set {a.iface} up; "
               f"sudo ethtool -s {a.iface} speed 10 duplex full autoneg off")
        time.sleep(3)
        for _ in range(a.rounds):
            for kind in totals:
                phase(kind, a.frames)
        for kind, (n, bad, lengths) in totals.items():
            check(kind, not bad, f"{bad} of {n} frames not right; lengths of the damaged ones (1518 sent): {lengths[:20]}")
    finally:
        far.sh(f"sudo nmcli device set {a.iface} managed yes || true; "
               f"sudo sysctl -q net.ipv6.conf.{a.iface}.disable_ipv6=0; sudo ip link set {a.iface} up")
        far.close()
        clear(dev, 0, 1, 2)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--far", metavar="USER@HOST")
    ap.add_argument("--iface", default="eth0")
    ap.add_argument("--not-inverted", dest="inverted", action="store_false")
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--frames", type=int, default=1000, help="in each phase")
    ap.add_argument("--rounds", type=int, default=4)
    ap.add_argument("--kinds", nargs="*", default=["quiet", "jack", "spare", "reload", "reload-spare"])
    ap.add_argument("--report", default="eth_duplex_report.md")
    a = ap.parse_args()
    if not a.model and not (a.port and a.far):
        ap.error("give --port and --far, or --model")
    model() if a.model else board(a)
    report(a.report, "10BASE-T: receiving while the chip sends")
    sys.exit(0 if all(ok for _, ok, _ in results) else 1)


if __name__ == "__main__":
    main()
