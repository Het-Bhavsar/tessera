# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Try EthRx both ways round: is the line still inverted, or did the rework swap A and B?

Nothing in the repository is changed; this only configures the receiving engine differently.
"""
import base64, subprocess, sys, time
sys.path.insert(0, r"C:\Users\sevak\tessera\fpga\vaaman\parts")
sys.path.insert(0, r"C:\Users\sevak\tessera\fpga\vaaman\bringup")
sys.path.insert(0, r"C:\Users\sevak\tessera\sdk")
import zlib
from eth_send import KIND, SRC, TD, Linux, ssh_cmd
from eth_recv import RD, SENDER, THEIRS, frame, read
from smoke import clear
from tessera import Tessera
from tessera.protocols import EthRx, EthTx

HOST, IFACE, N = "vicharak@192.168.29.51", "eth0", 30

dev = Tessera.serial("COM7", clock_hz=60_000_000, spi_hz=7_500_000)
far = Linux(HOST, IFACE)
far.sh(f"sudo nmcli device set {IFACE} managed no || true; "
       f"sudo sysctl -q net.ipv6.conf.{IFACE}.disable_ipv6=1; sudo ip link set {IFACE} up")
try:
    for inverted in (True, False):
        clear(dev, 0, 1, 2)
        tx = EthTx(dev, 1, TD)
        EthRx(dev, 0, RD, inverted=inverted)
        tx.send(b"\xff" * 6, SRC, KIND, b"link")
        if not far.carrier(True):
            print("inverted=%-5s : no link" % inverted, flush=True)
            continue
        code = base64.b64encode(SENDER.encode()).decode()
        p = subprocess.Popen(ssh_cmd(HOST, f"sudo python3 -c \"import base64; "
                                           f"exec(base64.b64decode('{code}'))\" {IFACE}"),
                             stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        seen, good, heads = 0, 0, set()
        for k in range(N):
            p.stdin.write(b"%d\n" % k)
            p.stdin.flush()
            end = time.time() + 1.0
            while time.time() < end:
                if (r := read(dev, 200)):
                    seen += 1
                    heads.add(r["head"][:8].hex())
                    f = frame(k)
                    whole = f + zlib.crc32(f).to_bytes(4, "little")
                    if r["fcs_ok"] and (r["head"], r["length"]) == (whole[:64], len(whole)):
                        good += 1
                    break
        p.stdin.close()
        p.wait(10)
        print("inverted=%-5s : %d frames seen, %d right, %d distinct 8-byte heads %s"
              % (inverted, seen, good, len(heads), sorted(heads)[:3]), flush=True)
finally:
    far.sh(f"sudo nmcli device set {IFACE} managed yes || true; "
           f"sudo sysctl -q net.ipv6.conf.{IFACE}.disable_ipv6=0; sudo ip link set {IFACE} up")
    far.close()
    clear(dev, 0, 1, 2)
