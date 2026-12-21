# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""The chip as a USB low-speed mouse with no host computer behind it, against a USB host model
written from the specification (tessera.devices.UsbHostController). Chip model; the same
scenarios run on the Verilog in test/test_usb_device.py."""

import random

import pytest

from tessera import Tessera, TesseraError
from tessera.bench import Bench, attach_model
from tessera.devices import UsbHostController
from tessera.protocols import UsbDevice
from tessera.regs import uio


def bus(clock=60_000_000, eng=1, requests=None, **kw):
    dev = Tessera()
    dev.t.clock_hz = clock
    b = attach_model(Bench(), dev.model)
    b.net("dm", uio(0), pull=1, push_pull=True)          # the pull-up on D- says "low speed"
    b.net("dp", uio(1), pull=0, push_pull=True)          # the host's pull-down
    dev.load(eng, [0xA5C3_96F0] * 256)                   # memory powers up random: assume nothing
    usb = UsbDevice(dev, eng, uio(0), requests=requests)
    host = b.add(UsbHostController("dp", "dm", clock // 1_500_000, **kw))
    return dev, b, usb, host


def go(dev, host, script, limit=3_000_000):
    host.run(script)
    n = 0
    while host.busy():
        dev.model.tick(1000)
        n += 1000
        assert n < limit, host.log[-5:]
    if host.error:
        raise host.error
    return host.result


def check(got):
    want = UsbDevice.mouse()
    assert got["device8"] == got["device"] == want[0x80, 6, 0x0100]
    assert got["config"] == want[0x80, 6, 0x0200] and got["config9"] == got["config"][:9]
    assert got["report"] == UsbDevice.MOUSE_REPORT
    assert got["product"] == "Tessera" and got["qualifier"] == "STALL"


def test_enumerates_and_moves():
    dev, b, usb, host = bus()
    check(go(dev, host, lambda h: h.enumerate()))
    usb.report(buttons=1, dx=5, dy=-3)
    usb.report(dx=-1)

    def polls(h):
        out = []
        for _ in range(5):
            out.append((yield from h.interrupt_in(1)))
            yield from h.idle(1600)                       # over a keep-alive each time
        return out
    assert go(dev, host, polls) == [bytes([1, 5, 253]), bytes([0, 255, 0]), None, None, None]
    assert b.conflicts == 0                               # nobody ever drove against the other
    # USB 2.0, 7.1.18.1: a device answers 2 to 6.5 bit times after the end of the packet
    assert all(2 <= t <= 6.5 for t in host.turnaround), (min(host.turnaround), max(host.turnaround))


@pytest.mark.parametrize("stretch", [0.985, 1.015])
def test_host_clock_off_by_1_5_percent(stretch):
    dev, b, usb, host = bus(stretch=stretch)
    check(go(dev, host, lambda h: h.enumerate()))


@pytest.mark.parametrize("gap", [2, 7])
def test_shortest_and_long_packet_gaps(gap):
    dev, b, usb, host = bus(gap=gap)
    check(go(dev, host, lambda h: h.enumerate()))


def test_tokens_right_after_a_keep_alive():
    """Hosts poll at the start of a frame, two bit times after the keep-alive: no token may be
    missed while the device decides that the keep-alive is not a bus reset."""
    dev, b, usb, host = bus()
    host.ka_first = True
    check(go(dev, host, lambda h: h.enumerate()))
    usb.report(dx=3)
    assert go(dev, host, lambda h: h.interrupt_in(1)) == bytes([0, 3, 0])
    assert all(e[4] is not None for e in host.log), [e for e in host.log if e[4] is None][:3]


def test_48_mhz():
    dev, b, usb, host = bus(clock=48_000_000)
    check(go(dev, host, lambda h: h.enumerate()))


@pytest.mark.parametrize("seed", range(4))
def test_damaged_packets(seed):
    """One packet in eight reaches the device with a flipped bit: tokens, data and ACKs. The
    device must ignore it, repeat what was not acknowledged, and lose or double nothing."""
    dev, b, usb, host = bus()
    rng = random.Random(seed)
    hits = []

    def corrupt(kind):
        if rng.randrange(8) == 0 and (not hits or hits[-1] < b.now - 3000 * 5):
            hits.append(b.now)
            return True
        return False
    host.corrupt = corrupt
    check(go(dev, host, lambda h: h.enumerate()))
    assert len(hits) > 3
    sent = [(rng.randrange(8), rng.randrange(-127, 128), rng.randrange(-127, 128)) for _ in range(6)]
    got = []

    def poll(h):
        return (yield from h.interrupt_in(1))
    for r in sent:
        usb.report(*r)
        got.append(go(dev, host, poll))
    assert got == [bytes([a, x & 255, y & 255]) for a, x, y in sent]


def test_other_devices_reset_and_polls_between_control_packets():
    dev, b, usb, host = bus()
    usb.report(dx=9)

    def script(h):
        yield from h.enumerate(address=23)
        yield from h.foreign(9)
        yield from h.foreign(23 ^ 1)
        # a mouse poll in the middle of a descriptor read
        yield from h.transaction("SETUP", 0, bytes([0x80, 6, 0, 1, 0, 0, 18, 0]), 0)
        a = yield from h.transaction("IN", 0, None, 1)
        r = yield from h.interrupt_in(1)
        c = yield from h.transaction("IN", 0, None, 0)
        d = yield from h.transaction("IN", 0, None, 1)
        yield from h.transaction("OUT", 0, b"", 1)
        assert a + c + d == UsbDevice.mouse()[0x80, 6, 0x0100] and r == bytes([0, 9, 0])
        return (yield from h.enumerate(address=100))      # bus reset: back to address 0
    check(go(dev, host, script))


def test_a_different_device_is_only_data():
    """The same program, other tables: a vendor device with one 60-byte and one 16-byte reply
    (16 is a multiple of the packet size: an empty packet ends it when the host asks for more)."""
    text = bytes(range(60))
    dev, b, usb, host = bus(requests={(0xC0, 1, 0): text, (0xC0, 2, 7): text[:16], (0x40, 3, 1): b""})

    def script(h):
        yield from h.reset()
        a = yield from h.control_in(0xC0, 1, 0, 0, 60)
        c = yield from h.control_in(0xC0, 2, 7, 0, 64)
        e = yield from h.control_in(0xC0, 1, 0, 0, 13)
        yield from h.control_out(0x40, 3, 1, 0)
        for req in ((0xC0, 1, 1, 0, 60), (0x80, 6, 0x100, 0, 18)):
            with pytest.raises(h.Stall):
                yield from h.control_in(*req)
        return a, c, e
    assert go(dev, host, script) == (text, text[:16], text[:13])


def test_descriptors_that_do_not_fit_are_refused():
    with pytest.raises(TesseraError, match="descriptors need"):
        bus(requests={(0xC0, 1, 0): bytes(300)})


def test_standalone_mouse_from_another_engine():
    """No host access at all: engine 2 plays movements from its memory over an engine link."""
    dev = Tessera()
    b = attach_model(Bench(), dev.model)
    b.net("dm", uio(0), pull=1, push_pull=True)
    b.net("dp", uio(1), pull=0, push_pull=True)
    UsbDevice(dev, 1, uio(0))
    path = [(0, 10, 0), (0, 0, 10), (0, -10, 0), (0, 0, -10)]
    UsbDevice.play(dev, 2, 1, path)
    host = b.add(UsbHostController("dp", "dm", 40))

    def script(h):
        yield from h.enumerate()
        out = []
        while len(out) < 6:
            r = yield from h.interrupt_in(1)
            if r:
                out.append(r)
            yield from h.idle(300)
        return out
    want = [UsbDevice.report_word(*p).to_bytes(4, "little")[:3] for p in path]
    got = go(dev, host, script)
    k = want.index(got[0])
    assert got == [want[(k + i) % 4] for i in range(6)]
