# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Build and check ARP, IPv4, ICMP echo and UDP frames (without FCS), written from RFC 826, 791,
792 and 768. Used as the PC's side in the tests of eth/ip_echo.tas; nothing here is shared with
that program or its driver."""

import struct


def csum(data):
    """The Internet checksum (RFC 1071): the ones' complement of the ones' complement sum."""
    data = bytes(data) + b"\0" * (len(data) % 2)
    s = sum(struct.unpack(f">{len(data) // 2}H", data))
    while s >> 16:
        s = (s & 0xFFFF) + (s >> 16)
    return s ^ 0xFFFF


def ether(dst, src, kind, payload):
    f = bytes(dst) + bytes(src) + struct.pack(">H", kind) + bytes(payload)
    return f + bytes(max(0, 60 - len(f)))


def ipv4(src, dst, proto, payload, ident=0x4321, ttl=64):
    h = struct.pack(">BBHHHBBH4s4s", 0x45, 0, 20 + len(payload), ident, 0x4000, ttl, proto, 0,
                    bytes(src), bytes(dst))
    return h[:10] + struct.pack(">H", csum(h)) + h[12:] + bytes(payload)


def arp_request(mac, ip, target, to=b"\xff" * 6):
    body = struct.pack(">HHBBH6s4s6s4s", 1, 0x0800, 6, 4, 1, bytes(mac), bytes(ip), bytes(6), bytes(target))
    return ether(to, mac, 0x0806, body)


def ping(mac, dst_mac, ip, dst, ident, seq, data):
    body = struct.pack(">BBHHH", 8, 0, 0, ident, seq) + bytes(data)
    body = body[:2] + struct.pack(">H", csum(body)) + body[4:]
    return ether(dst_mac, mac, 0x0800, ipv4(ip, dst, 1, body))


def udp(mac, dst_mac, ip, dst, sport, dport, data):
    n = 8 + len(data)
    head = struct.pack(">HHHH", sport, dport, n, 0)
    c = csum(bytes(ip) + bytes(dst) + struct.pack(">BBH", 0, 17, n) + head + bytes(data)) or 0xFFFF
    return ether(dst_mac, mac, 0x0800, ipv4(ip, dst, 17, head[:6] + struct.pack(">H", c) + bytes(data)))


def _ip(f):
    assert f[12:14] == b"\x08\0" and f[14] == 0x45, f[:20].hex()
    n = struct.unpack(">H", f[16:18])[0]
    assert csum(f[14:34]) == 0, "IP header checksum"
    assert 20 <= n <= len(f) - 14
    return f[26:30], f[30:34], f[23], f[34:14 + n]


def _swapped(a, q):
    assert len(a) == len(q), (len(a), len(q))
    assert a[:6] == q[6:12] and a[6:12] == q[:6], "Ethernet addresses"
    src, dst, proto, body = _ip(a)
    qs, qd, qp, qbody = _ip(q)
    assert (src, dst, proto) == (qd, qs, qp), "IP addresses"
    return body, qbody


def check_arp_reply(a, mac, ip, their_mac, their_ip):
    assert len(a) == 60 and a[:14] == bytes(mac) + bytes(their_mac) + b"\x08\x06", a.hex()
    want = struct.pack(">HHBBH6s4s6s4s", 1, 0x0800, 6, 4, 2, their_mac, their_ip, mac, ip)
    assert a[14:42] == want, a[14:42].hex()


def check_ping_reply(a, q):
    body, asked = _swapped(a, q)
    assert body[:2] == b"\0\0" and csum(body) == 0, "ICMP type or checksum"
    assert body[4:] == asked[4:], "identifier, sequence number, data"


def check_udp_reply(a, q):
    body, asked = _swapped(a, q)
    assert body[:2] == asked[2:4] and body[2:4] == asked[:2] and body[8:] == asked[8:]
    pseudo = a[26:34] + struct.pack(">BBH", 0, 17, len(body))
    assert csum(pseudo + body) == 0, "UDP checksum"
