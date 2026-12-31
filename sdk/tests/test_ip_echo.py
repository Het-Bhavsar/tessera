# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""A 10BASE-T station in one engine: ARP, ping and UDP echo with no host computer. The other side
builds its frames and checks the answers with the helpers below, written from RFC 826, 791, 792
and 768; the wire is EthPhy and eth_decode, written from IEEE 802.3. Chip model; the Verilog runs
test/test_ip_echo.py with the same helpers (tessera.netcheck)."""

import random

import pytest

from tessera import Tessera
from tessera.bench import Bench, attach_model
from tessera.decode import eth_decode
from tessera.devices import EthPhy
from tessera.netcheck import (arp_request, check_arp_reply, check_ping_reply, check_udp_reply, ping,
                              udp)
from tessera.protocols import IpEcho
from tessera.regs import ui, uo

MAC, IP = bytes.fromhex("0200c0a80142"), bytes([192, 168, 1, 66])
PC, PCIP = bytes.fromhex("3c5282aa1b07"), bytes([192, 168, 1, 10])


def link(eng=0, nlp=960_000, rest_high=False):
    dev = Tessera()
    b = attach_model(Bench(), dev.model)
    b.net("tp", uo(3), push_pull=True)
    b.net("tn", uo(4), push_pull=True)
    b.net("rd", ui(3), pull=int(rest_high))
    dev.load(eng, [0xA5C3_96F0] * 256)                   # memory powers up random: assume nothing
    IpEcho(dev, eng, uo(3), ui(3), MAC, IP, nlp_interval=nlp, rest_high=rest_high)
    return dev, b, b.add(EthPhy("rd", rest_high=rest_high))


def answers(dev, b, phy, frame, clocks=25_000, **kw):
    at = b.now
    phy.send(frame, **kw)
    dev.model.tick(clocks)
    frames, pulses = eth_decode(b.trace["tp"][at:], b.trace["tn"][at:])
    for f in frames:
        assert f["preamble_ok"] and f["fcs_ok"], f
        assert 2.3 <= f["tp_idl_bits"] <= 3.3, f["tp_idl_bits"]
    return [f["frame"][:-4] for f in frames]


def test_arp_ping_udp():
    dev, b, phy = link()
    a, = answers(dev, b, phy, arp_request(PC, PCIP, IP))
    check_arp_reply(a, PC, PCIP, MAC, IP)
    a, = answers(dev, b, phy, arp_request(PC, PCIP, IP, to=MAC))      # a unicast refresh
    check_arp_reply(a, PC, PCIP, MAC, IP)
    for n in (0, 1, 18, 56, 57):                                      # 56 is what `ping` sends
        q = ping(PC, MAC, PCIP, IP, 0x1234, n, bytes(range(n)))
        a, = answers(dev, b, phy, q)
        check_ping_reply(a, q)
    q = udp(PC, MAC, PCIP, IP, 40000, 7, b"hello, chip")
    a, = answers(dev, b, phy, q)
    check_udp_reply(a, q)


def test_receiver_that_rests_high():
    """The bench's MAX3485: right way up, high on a quiet line. On the board on 31 Dec 2026 the station
    answered nothing until it was told."""
    dev, b, phy = link(rest_high=True)
    a, = answers(dev, b, phy, arp_request(PC, PCIP, IP))
    check_arp_reply(a, PC, PCIP, MAC, IP)
    for n in (0, 56):
        q = ping(PC, MAC, PCIP, IP, 0x1234, n, bytes(range(n)))
        a, = answers(dev, b, phy, q)
        check_ping_reply(a, q)


def test_ping_checksum_carry():
    """The ICMP checksum is patched by adding 0x0800: every carry case, by choice of payload."""
    dev, b, phy = link()
    from tessera.netcheck import csum
    seen = set()
    for want in (0x0000, 0x07FF, 0xF7FE, 0xF7FF, 0xF800, 0xF8FF, 0xFFFE):
        body = bytes([8, 0, 0, 0, 0, 1, 0, 1])
        fill = (0xFFFF - want - (0xFFFF - csum(body + b"\0\0"))) % 0xFFFF
        q = ping(PC, MAC, PCIP, IP, 1, 1, fill.to_bytes(2, "big"))
        seen.add(q[36:38])
        a, = answers(dev, b, phy, q)
        check_ping_reply(a, q)
    assert len(seen) >= 6


def test_longest_frame_and_one_byte_more():
    dev, b, phy = link()
    n = IpEcho.MAX - 4 - 42
    q = ping(PC, MAC, PCIP, IP, 7, 1, random.Random(3).randbytes(n))
    a, = answers(dev, b, phy, q, clocks=45_000)
    check_ping_reply(a, q)
    assert answers(dev, b, phy, ping(PC, MAC, PCIP, IP, 7, 2, bytes(n + 1)), clocks=45_000) == []
    assert answers(dev, b, phy, ping(PC, MAC, PCIP, IP, 7, 3, bytes(1472)), clocks=90_000) == []
    q = ping(PC, MAC, PCIP, IP, 7, 4, b"still here")
    a, = answers(dev, b, phy, q)
    check_ping_reply(a, q)


def test_what_must_not_be_answered():
    dev, b, phy = link()
    good = ping(PC, MAC, PCIP, IP, 1, 1, b"x" * 20)
    other = bytes([192, 168, 1, 67])
    tcp = bytearray(good)
    tcp[23] = 6
    frag = bytearray(good)
    frag[20] |= 0x20
    options = bytearray(good)
    options[14] = 0x46
    reply = bytearray(good)
    reply[34] = 0
    is_at = bytearray(arp_request(PC, PCIP, IP))
    is_at[21] = 2
    ipv6 = bytearray(good)
    ipv6[12:14] = b"\x86\xdd"
    for q in (arp_request(PC, PCIP, other), ping(PC, MAC, PCIP, other, 1, 1, b""),
              ping(PC, bytes.fromhex("0200c0a80143"), PCIP, IP, 1, 1, b""),
              ping(PC, bytes.fromhex("0300c0a80142"), PCIP, IP, 1, 1, b""),
              udp(PC, MAC, PCIP, IP, 5, 8, b"port 8"), tcp, frag, options, reply, is_at, ipv6):
        assert answers(dev, b, phy, bytes(q)) == []
    assert answers(dev, b, phy, good, corrupt=True) == []
    a, = answers(dev, b, phy, good)
    check_ping_reply(a, good)


def test_link_pulses_junk_and_back_to_back():
    """Link pulses go out on time while the other side's pulses and broken bursts come in, and a
    ping right after each of them is answered."""
    dev, b, phy = link(nlp=30_000)
    rng = random.Random(5)
    for k in range(6):
        burst = [1] * 6 + [0] * 200 if k % 2 == 0 else \
            [v for _ in range(rng.randrange(20, 60)) for v in ([1] * 3 + [0] * 3)] + [0] * 300
        phy.queue.append(burst)                            # a link pulse, or a preamble cut short
        q = ping(PC, MAC, PCIP, IP, 2, k, bytes(rng.randbytes(rng.randrange(60))))
        a = answers(dev, b, phy, q, clocks=20_000)
        assert len(a) == 1
        check_ping_reply(a[0], q)
    at = b.now
    dev.model.tick(200_000)
    _, pulses = eth_decode(b.trace["tp"][at:], b.trace["tn"][at:])
    gaps = [y[0] - x[0] for x, y in zip(pulses, pulses[1:])]
    assert len(pulses) >= 6 and all(w == 6 for _, w in pulses), pulses
    assert all(abs(g - 30_000) < 100 for g in gaps), gaps


@pytest.mark.parametrize("eng", [1, 2])
def test_any_engine(eng):
    dev, b, phy = link(eng)
    q = ping(PC, MAC, PCIP, IP, 9, 9, b"any engine")
    a, = answers(dev, b, phy, q)
    check_ping_reply(a, q)
