# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Send datagrams of many lengths to UDP port 7 and compare what comes back."""
import os
import socket
import sys

s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.settimeout(5)
s.connect((sys.argv[1], 7))
lengths = [0, 1, 2, 17, 18, 19, 63, 100, 101, 200, 250]
for n in lengths:
    data = os.urandom(n)
    s.send(data)
    assert s.recv(2000) == data, n
print(f"{len(lengths)} datagrams of 0 to {max(lengths)} bytes came back unchanged")
