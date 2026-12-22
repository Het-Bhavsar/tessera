# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""USB Power Delivery both ways: one engine (usbpd/port.tas) on the chip's Verilog talks to an outside
charger that has its own coding, CRC and timers (parts.Charger). sigrok reads the wire too."""
import pytest

from parts import Charger, us
from rtl import sigrok
from tessera.device import TesseraError
from tessera.protocols import UsbPdPort
from tessera.regs import uio
from test_drawn import chip

CAPS, REQUEST, ACCEPT, PS_RDY, GOODCRC = 1, 2, 3, 6, 1
PDOS = [0x0A01912C, 0x0002D0C8]                  # 5 V 3 A, 9 V 2 A
RDO = 2 << 28 | 200 << 10 | 200                  # the second offer, 2 A


def contract(broken=None, **charger):
    """The whole agreement on 9 V. Returns the transport, the charger and the port."""
    t, dev = chip(broken)
    src = t.add(Charger(uio(3), PDOS, **charger))
    t.tick(5000)
    port = UsbPdPort(dev, 0, uio(3))
    t.tick(5000)
    src.at(t.now + 10, (CAPS, tuple(PDOS)))
    header, objects = port.receive()
    assert (header & 31, header >> 12 & 7, objects) == (CAPS, 2, PDOS)
    assert port.send(REQUEST, [RDO])
    assert [port.receive()[0] & 31 for _ in range(2)] == [ACCEPT, PS_RDY]
    t.tick(us(1500))
    assert src.waiting is None and src.given_up == []
    assert [o for h, o in src.log if h >> 12 & 7] and all(o == [RDO] for h, o in src.log if h >> 12 & 7)
    return t, src, port


@pytest.mark.parametrize("rate", [0.9, 1.0, 1.1])
def test_agrees_on_9_volts(rate):
    t, src, port = contract(rate=rate)
    assert src.sent == 4                         # offer, GoodCRC, accept, ready: nothing had to be repeated
    assert len(src.ack_us) == 3 and all(25 <= a <= 195 for a in src.ack_us)
    if rate == 1.0:
        read = lambda c: sigrok(t.log, t.now, {"cc1": uio(3)}, "usb_power_delivery", classes=c, name="usbpd")   # noqa: E731
        assert read("warnings") == [] and len(read("sop")) == len(read("eop")) == 8
        assert [x.split(" ", 1)[1] for x in read("src")] == ["SRC[0]: SOURCE CAP", "SRC[0]: GOOD CRC", "SRC[1]: ACCEPT",
                                                             "SRC[2]: PS RDY"]
        assert [x.split(" ", 1)[1] for x in read("snk")] == ["SNK[0]: GOOD CRC", "SNK[0]: REQUEST", "SNK[1]: GOOD CRC",
                                                             "SNK[2]: GOOD CRC"]


def test_late_start():
    """Most of the preamble lost: 12 bits are enough to find where a bit starts."""
    contract(lead=12)


def test_repeats_until_acknowledged():
    t, src, port = contract(mute=2)
    assert len([1 for h, o in src.log if o]) == 3            # the same request, three times


def test_ignores_damaged_and_cut_off_messages():
    t, src, port = contract(damage=1)
    assert src.sent == 5
    t, src, port = contract(cut=2)
    assert src.sent == 6


def test_says_when_nobody_answers():
    t, dev = chip()
    port = UsbPdPort(dev, 0, uio(3))
    t.tick(5000)
    assert port.send(REQUEST, [RDO]) is False
    read = sigrok(t.log, t.now, {"cc1": uio(3)}, "usb_power_delivery", classes="snk", name="usbpd")
    assert read == ["(r2) SNK[0]: REQUEST"] * 4              # one send, three repeats
    src = t.add(Charger(uio(3), PDOS))                       # it still works afterwards
    src.at(t.now + 10, (CAPS, tuple(PDOS)))
    assert port.receive()[1] == PDOS


def test_longest_message():
    t, dev = chip()
    pdos = [0x0A01912C + k * 0x01010101 for k in range(7)]
    src = t.add(Charger(uio(3), pdos))
    port = UsbPdPort(dev, 0, uio(3))
    t.tick(5000)
    src.at(t.now + 10, (CAPS, tuple(pdos)))
    t.tick(us(3000))                                         # the host is away: the chip has acknowledged alone
    assert len(src.ack_us) == 1 and src.sent == 1
    assert port.receive()[1] == pdos


def test_noise_does_not_block_sending():
    t, dev = chip()
    src = t.add(Charger(uio(3), PDOS))
    port = UsbPdPort(dev, 0, uio(3))
    t.tick(5000)
    for width in (150, 200, 230, 90, 200, 5, 199):           # single pulses that look like a preamble
        src.drive[uio(3)] = 0
        t._outside()
        t.tick(width)
        src.drive[uio(3)] = None
        t._outside()
        t.tick(width)
    t.tick(us(300))
    assert port.send(REQUEST, [RDO]) is True


@pytest.mark.parametrize("old,new,damage", [
    ("ld y, [GOOD]", "mov y, x", 1), ("and x, 14\n        shl x, 8", "and x, 12\n        shl x, 8", 0),
    ("set t, 1920", "set t, 60000", 0)], ids=["no CRC check", "wrong number", "too late"])
def test_the_checks_notice_a_broken_program(old, new, damage):
    with pytest.raises((AssertionError, TesseraError)):
        t, src, port = contract(("usbpd/port.tas", old, new), damage=damage)
        assert all(25 <= a <= 195 for a in src.ack_us) and src.sent == 4 + damage
