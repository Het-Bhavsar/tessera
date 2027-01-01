# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""10BASE-T frames from the chip into the network port of a real Linux computer.

    python eth_send.py --port /dev/ttyACM0 --mhz 60 --listen user@computer --iface eth0
    python eth_send.py --model                          # chip model + decoder

The computer needs ssh, tcpdump, ethtool and sudo without a password, and another way in than this
port: the port is set to 10 Mbit/s half duplex for the test and put back to automatic afterwards.
The Vaaman's own Ethernet port will do. ssh has to work without a question of any kind: see ssh_cmd().

Wires (Vaaman outer header; jack: HanRun HR911105A, transformer inside):
  TD+  pin 32 (uio[4])   47 ohm, then 100 nF in series, to jack P3
  TD-  pin 36 (uio[5])   47 ohm to jack P6
  P3/P6 are the jack's receive pair: over a straight cable they reach the pair the computer listens
  on. The other jack pins stay open. The capacitor keeps DC out of the transformer.

Checks, then writes eth_send_report.md:
  no signal          the engine is stopped: the computer sees no link
  link pulses        one frame, then only link pulses: the link comes up and stays up
  frames             random broadcast frames of 60 to 120 bytes all arrive, in order, byte for byte
  wrong checksum     frames with an inverted FCS: none is delivered, the computer counts CRC errors
"""

import argparse
import os
import random
import struct
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "bringup")]

import smoke  # noqa: E402  (also puts the SDK on the path)
from smoke import check, clear  # noqa: E402
from tessera import Tessera  # noqa: E402
from tessera.protocols import EthTx  # noqa: E402
from tessera.regs import uio  # noqa: E402

TD, SRC, KIND = uio(4), b"\x02\x00\x00\x00\x00\x01", 0x88B5            # EtherType for experiments


def ssh_cmd(host, *args):
    """An ssh command line that fails instead of waiting.

    Everything here captures ssh's output, so whatever ssh prints to ask a question goes into a pipe
    nobody reads, while its stdin is still the console: ask, and the script stops for ever with
    nothing printed. On a machine whose ssh had no key for this host it therefore fell back to
    password authentication and hung on the invisible prompt (Windows, 29 Dec 2026). BatchMode makes
    every such question an error; -T does the same for a password prompt from sudo on the far end.
    Callers add stdin=DEVNULL and a timeout, so neither ssh nor the far end can stall a run.
    """
    return ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10",
            "-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=3", host, *args]


class BadFcs(EthTx):
    """The same frames with every bit of the checksum inverted."""

    @classmethod
    def program_text(cls, body, nlp_interval=960_000):
        text = super().program_text(body, nlp_interval)
        assert text.count("mov x, crc") == 1
        return text.replace("mov x, crc", "mov x, ~crc")


class Linux:
    """The far end on the board: a Linux computer's network port, over ssh."""

    def __init__(self, host, iface):
        self.host, self.iface = host, iface
        self.sh(f"sudo ip link set {iface} up; sudo ethtool -s {iface} speed 10 duplex half autoneg off")

    def sh(self, cmd, timeout=60):
        p = subprocess.run(ssh_cmd(self.host, cmd), stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=timeout)
        if p.returncode:                        # say what went wrong: check=True hides stderr
            raise RuntimeError(f"ssh {self.host}: {cmd!r} -> {p.returncode}: {p.stderr.strip()}")
        return p.stdout

    def carrier(self, want, wait=12):
        """The link state after waiting up to `wait` seconds for `want`."""
        end = time.time() + wait
        while True:
            got = self.sh(f"cat /sys/class/net/{self.iface}/carrier").strip() == "1"
            if got == want or time.time() > end:
                return got
            time.sleep(0.5)

    def full_duplex(self):
        """The port goes down and up for it. Changed while the link is up, the Vaaman's port (stmmac) says full but its
        MAC stays at half: it then takes a frame from the chip for a collision and cuts its own short (31 Dec 2026)."""
        self.sh(f"sudo ethtool -s {self.iface} speed 10 duplex full autoneg off; "
                f"sudo ip link set {self.iface} down; sudo ip link set {self.iface} up")

    def crc_errors(self):
        out = self.sh(f"sudo ethtool -S {self.iface}")
        return sum(int(x.split(":")[1]) for x in out.splitlines() if "rx_crc_error" in x)

    def during(self, send):
        """The frames that arrive while `send()` runs, and the CRC errors counted."""
        before = self.crc_errors()
        p = subprocess.Popen(ssh_cmd(self.host, f"sudo timeout 600 tcpdump -i {self.iface} -U -w - ether proto {KIND}"),
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        while b"listening" not in (line := p.stderr.readline()):
            if not line:
                raise RuntimeError("tcpdump did not start")
        try:
            send()
            time.sleep(1.5)
        finally:
            self.sh("sudo pkill -INT -f '[t]cpdump -i " + self.iface + " -U -w -'")
        cap, frames, at = p.communicate(timeout=20)[0], [], 24
        while at + 16 <= len(cap):
            n = struct.unpack_from("<I", cap, at + 8)[0]
            frames.append(cap[at + 16:at + 16 + n])
            at += 16 + n
        return frames, self.crc_errors() - before

    def close(self):
        self.sh(f"sudo ethtool -s {self.iface} autoneg on")


class ModelWire:
    """The same far end beside the chip model: the pins, decoded by tessera.decode."""

    def __init__(self, dev):
        self.dev = dev

    def record(self, clocks, send=lambda: None):
        from tessera.decode import eth_decode
        from tessera.sim import Recorder
        rec = Recorder(self.dev.model, {"p": TD, "n": TD + 1})
        send()
        self.dev.wait(clocks)
        rec.stop()
        return eth_decode(rec["p"], rec["n"])

    def carrier(self, want):
        return len(self.record(60_000)[1]) >= 2

    def during(self, send):
        frames = self.record(10_000, send)[0]
        return [f["frame"][:-4] for f in frames if f["fcs_ok"]], sum(not f["fcs_ok"] for f in frames)

    def close(self):
        pass


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--listen", metavar="USER@HOST", help="the computer at the other end of the cable")
    ap.add_argument("--iface", default="eth0")
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--mhz", type=float, default=60.0)
    ap.add_argument("--frames", type=int, help="default 200, on the model 3")
    ap.add_argument("--report", default="eth_send_report.md")
    a = ap.parse_args()
    if not a.model and not (a.port and a.listen):
        ap.error("give --port and --listen, or --model")
    if a.mhz != 60:
        ap.error("10BASE-T needs a 60 MHz clock (3 clocks per chip)")
    n = a.frames or (3 if a.model else 200)
    dev = Tessera() if a.model else Tessera.serial(a.port, clock_hz=60_000_000, spi_hz=7_500_000)
    far = ModelWire(dev) if a.model else Linux(a.listen, a.iface)
    nlp = 16_000 if a.model else 960_000                # 16 ms on the wire; shorter on the slow model
    rng = random.Random(1)

    def payload(k):
        return k.to_bytes(2, "big") + bytes(rng.getrandbits(8) for _ in range(rng.randint(44, 104)))
    try:
        clear(dev, 0, 1, 2)
        check("no signal, no link", not far.carrier(False))
        tx = EthTx(dev, 1, TD, nlp_interval=nlp)
        tx.send(b"\xff" * 6, SRC, KIND, b"link")
        check("link pulses bring the link up", far.carrier(True))
        sent = []
        got, bad = far.during(lambda: sent.extend(tx.send(b"\xff" * 6, SRC, KIND, payload(k)) for k in range(n)))
        check("frames arrive byte for byte", got == sent and not bad,
              f"{sum(f in sent for f in got)} of {n} right, {len(got)} received, {bad} CRC errors")
        check("the link stays up", far.carrier(True))
        wrong, m = BadFcs(dev, 1, TD, nlp_interval=nlp), max(1, n // 10)
        wrong.send(b"\xff" * 6, SRC, KIND, b"link")        # at once: a new driver stops the link pulses
        check("the link is still up", far.carrier(True))
        got, bad = far.during(lambda: [wrong.send(b"\xff" * 6, SRC, KIND, payload(k)) for k in range(m)])
        check("a wrong checksum is refused", not got and bad == m, f"{m} sent, {len(got)} delivered, {bad} CRC errors")
        clear(dev, 1)
        check("no pulses, link lost", not far.carrier(False))
    except Exception as e:                      # a lost link still leaves a report
        check("run", False, f"{type(e).__name__}: {e}")
    finally:
        far.close()
    smoke.report(a.report, "10BASE-T into a real network port")
    return 0 if all(ok for _, ok, _ in smoke.results) else 1


if __name__ == "__main__":
    sys.exit(main())
