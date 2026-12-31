# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""A real computer pings the chip: one engine is a 10BASE-T station with an IP address (eth/ip_echo.tas).

    python eth_ping.py --port /dev/ttyACM0 --far user@computer --iface eth0
    python eth_ping.py --model                          # chip model + a PHY model

Wires and computer: those of eth_recv.py, with the receiver the right way up (its --not-inverted; the station
has no setting for the other way). The MAX3485's output rests high: IpEcho(rest_high=True). The port gets the address 192.168.77.1 for the test and loses it afterwards.

After loading, no command is sent to the chip until the end: engine 0 answers by itself. Checks, then writes
eth_ping_report.md: ping at several sizes, the computer's ARP table, UDP echo (port 7) of 0 to 250 bytes compared
byte for byte, silence for an address nobody has, and that the engine never needed the host."""

import argparse
import base64
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "bringup")]

from eth_recv import RD  # noqa: E402
from eth_send import TD, Linux  # noqa: E402
from smoke import check, clear, report, results  # noqa: E402
from tessera import Tessera  # noqa: E402
from tessera.protocols import IpEcho  # noqa: E402

MAC, CHIP, PC, NOBODY = "02:00:c0:a8:4d:42", "192.168.77.66", "192.168.77.1", "192.168.77.67"
UDP = os.path.join(HERE, "..", "..", "..", "linux", "udp_echo.py")


def station(dev):
    clear(dev, 0, 1, 2)
    IpEcho(dev, 0, TD, RD, bytes.fromhex(MAC.replace(":", "")), bytes(map(int, CHIP.split("."))), rest_high=True)


def board(a):
    dev, far = Tessera.serial(a.port, clock_hz=60_000_000, spi_hz=7_500_000), Linux(a.far, a.iface)
    try:
        far.sh(f"sudo nmcli device set {a.iface} managed no || true; sudo ip addr add {PC}/24 dev {a.iface}; "
               f"sudo ip link set {a.iface} up")
        station(dev)
        if not check("link", far.carrier(True)):
            return
        time.sleep(1)
        errors = far.crc_errors()
        for size, count in ((56, a.count), (0, 100), (18, 100), (200, 100), (250, 100)):
            out = far.sh(f"sudo ping -q -c {count} -i 0.02 -W 1 -s {size} {CHIP} || true", timeout=count * 1.1 + 30)
            got = re.search(r"(\d+) packets transmitted, (\d+) (?:packets )?received", out)
            times = re.search(r"= ([\d./]+) ms", out)
            check(f"ping, {size} bytes of data", got and got[1] == got[2] == str(count),
                  f"{got[2]} of {got[1]} answered" + (f"; min/avg/max/mdev {times[1]} ms" if times else "") if got else out[-200:])
        neigh = far.sh(f"ip neigh show dev {a.iface}")
        check("the computer learned the chip's address by ARP", f"{CHIP} lladdr {MAC}" in neigh, neigh.strip())
        code = base64.b64encode(open(UDP, "rb").read()).decode()
        out = far.sh(f"python3 -c \"import base64; exec(base64.b64decode('{code}'))\" {CHIP} 2>&1 || true")
        check("UDP echo", "came back unchanged" in out, out.strip()[-200:])
        out = far.sh(f"sudo ping -q -c 3 -W 1 {NOBODY} || true")
        check("an address nobody has stays silent", bool(re.search(r" 0 (packets )?received", out)), NOBODY)
        errors = far.crc_errors() - errors
        check("every frame from the chip had a right checksum", errors == 0, f"{errors} CRC errors at the computer's port")
        st = dev.status(0)
        check("no host needed", st["rx_count"] == st["tx_count"] == 0, "nothing waiting in engine 0's FIFOs")
    finally:
        far.sh(f"sudo ip addr del {PC}/24 dev {a.iface} || true; sudo nmcli device set {a.iface} managed yes || true")
        far.close()
        clear(dev, 0, 1, 2)


def model():
    from tessera.bench import Bench, attach_model
    from tessera.decode import eth_decode
    from tessera.devices import EthPhy
    from tessera.netcheck import check_ping_reply, ping
    dev = Tessera()
    b = attach_model(Bench(), dev.model)
    b.net("tp", TD, push_pull=True)
    b.net("tn", TD + 1, push_pull=True)
    b.net("rd", RD, pull=1)
    station(dev)
    phy = b.add(EthPhy("rd", rest_high=True))
    pc = bytes.fromhex("3c5282aa1b07")
    q = ping(pc, bytes.fromhex(MAC.replace(":", "")), bytes(map(int, PC.split("."))), bytes(map(int, CHIP.split("."))),
             1, 1, bytes(range(56)))
    at = b.now
    phy.send(q)
    dev.wait(25_000)
    frames = eth_decode(b.trace["tp"][at:], b.trace["tn"][at:])[0]
    if check("one answer, right checksum", len(frames) == 1 and frames[0]["fcs_ok"], f"{len(frames)} frames"):
        check_ping_reply(frames[0]["frame"][:-4], q)
        check("ping", True, "the answer is the one RFC 792 asks for")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--far", metavar="USER@HOST")
    ap.add_argument("--iface", default="eth0")
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--count", type=int, default=1000, help="pings of the usual size")
    ap.add_argument("--report", default="eth_ping_report.md")
    a = ap.parse_args()
    if not a.model and not (a.port and a.far):
        ap.error("give --port and --far, or --model")
    model() if a.model else board(a)
    report(a.report, "A computer pings the chip")
    return 0 if all(ok for _, ok, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main())
