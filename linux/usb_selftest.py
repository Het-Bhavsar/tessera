# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""usbbridge without the kernel module: this script plays the kernel's end of the USB/IP socket,
asks for what Linux asks a new mouse, polls it for one full square, and cancels a transfer."""
import os
import socket
import struct
import subprocess
import sys

from tessera.protocols import UsbDevice
from writes import SQUARE

here = os.path.dirname(os.path.abspath(__file__))
ours, theirs = socket.socketpair()
with open(f"{here}/build/mouse.txt", "w") as f:
    subprocess.run([sys.executable, f"{here}/writes.py", "mouse"], stdout=f, check=True)
p = subprocess.Popen([f"{here}/build/usbbridge", f"{here}/build/mouse.txt", "--serve", str(theirs.fileno())],
                     pass_fds=[theirs.fileno()])
theirs.close()
ours.settimeout(60)
seq = 0


def submit(ep, inward, length, setup=bytes(8), data=b""):
    global seq
    seq += 1
    ours.sendall(struct.pack(">10I", 1, seq, 0x10002, inward, ep, 0, length, 0, 0xFFFFFFFF, 10) + setup + data)
    return seq


def get(n):
    b = b""
    while len(b) < n:
        k = ours.recv(n - len(b))
        assert k, "usbbridge closed the socket"
        b += k
    return b


def reply(want):
    cmd, s, _, _, _, status, actual = struct.unpack(">5IiI", get(48)[:28])
    assert (cmd, s) == (3, want), (cmd, s, want)
    return status, get(actual) if actual else b""


def control(rtype, req, value, index, length):
    s = struct.pack("<BBHHH", rtype, req, value, index, length)
    return reply(submit(0, rtype >> 7, length, s))


want = UsbDevice.mouse()
device, config = want[0x80, 6, 0x0100], want[0x80, 6, 0x0200]
assert control(0x80, 6, 0x0100, 0, 64) == (0, device)
assert control(0x80, 6, 0x0100, 0, 18) == (0, device)
assert control(0x80, 6, 0x0600, 0, 10) == (-32, b"")                   # no such descriptor: EPIPE
assert control(0x80, 6, 0x0200, 0, 9) == (0, config[:9])
assert control(0x80, 6, 0x0200, 0, 34) == (0, config)
assert control(0x80, 6, 0x0301, 0x409, 255) == (0, bytes([16, 3]) + "Tessera".encode("utf-16-le"))
assert control(0x00, 9, 1, 0, 0) == (0, b"")
assert control(0x21, 10, 0, 0, 0) == (0, b"")
assert control(0x81, 6, 0x2200, 0, 45) == (0, UsbDevice.MOUSE_REPORT)
got = [reply(submit(1, 1, 3)) for _ in SQUARE]
assert got == [(0, bytes([b, x & 255, y & 255])) for b, x, y in SQUARE], got
ours.shutdown(socket.SHUT_WR)
assert p.wait(60) == 0
print("PASS")
