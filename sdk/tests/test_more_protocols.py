# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""SDK drivers for I2C read, SPI target, JTAG, SWD, PS/2, CAN frames, USB packets and
10BASE-T, run on the whole-chip model against the device models in tessera.devices and
checked by the independent decoders in tessera.decode (the same models and decoders the RTL
tests in test/test_new_protocols.py use)."""

import pytest

from tessera import Tessera
from tessera.bench import Bench, Device, attach_model
from tessera.decode import can_decode, eth_decode, i2c_decode, ps2_decode, usb_decode
from tessera.devices import (CanNode, I2cDevice, JtagTap, Ps2Keyboard, SpiHostDevice,
                             SwdTarget)
from tessera.protocols import (CanRx, CanTx, EthTx, I2cBus, JtagHost, Ps2Device, Ps2Host,
                               SpiTarget, SwdHost, UsbTx)
from tessera.regs import ui, uio, uo
from tessera.sim import Recorder


def board():
    dev = Tessera()
    return dev, attach_model(Bench(), dev.model)


def test_i2c_register_read_with_stretching():
    dev, b = board()
    b.net("sda", uio(0))
    b.net("scl", uio(1))
    mem = bytes((i * 7 + 3) & 0xFF for i in range(256))
    tgt = b.add(I2cDevice("sda", "scl", 0x50, mem=mem, stretch=100))
    bus = I2cBus(dev, 0, uio(0), uio(1), hz=400_000)
    assert bus.write(0x50, bytes([0x10, 0xAA])) == [True, True, True]
    assert bus.read_reg(0x50, 0x10, 2) == bytes([0xAA, mem[0x11]])
    assert bus.read(0x51, 1) is None                       # nobody at 0x51: NACK
    assert tgt.stretched > 0
    segs = i2c_decode(b.trace["sda"], b.trace["scl"])
    assert segs[2] == [(0xA1, True), (0xAA, True), (mem[0x11], False)]


def test_spi_target_all_modes():
    for mode in (0, 1, 2, 3):
        dev, b = board()
        mosi, sck, cs, miso = ui(3), ui(4), ui(5), uo(1)
        for name, p in (("mosi", mosi), ("sck", sck), ("cs", cs), ("miso", miso)):
            b.net(name, p, push_pull=True)
        h = b.add(SpiHostDevice("sck", "cs", "mosi", "miso", half=12, cpol=mode >> 1,
                                cpha=mode & 1))
        t = SpiTarget(dev, 0, mosi, sck, cs, miso, mode=mode)
        dev.wait(50)
        t.reply(b"\xc3\x5a")
        h.transfer(b"\x12\x34")
        while h.busy():
            dev.wait(100)
        assert t.received(2) == b"\x12\x34"
        assert h.frames == [(b"\x12\x34", b"\xc3\x5a")]


def test_jtag_idcode_user_register_bypass():
    dev, b = board()
    tck, tdi, tms, tdo = uo(1), uo(2), uo(3), ui(3)
    for name, p in (("tck", tck), ("tdi", tdi), ("tms", tms), ("tdo", tdo)):
        b.net(name, p, push_pull=True)
    tap = b.add(JtagTap("tck", "tms", "tdi", "tdo"))
    j = JtagHost(dev, 0, tck, tms, tdi, tdo, hz=3_000_000)
    assert j.idcode() == 0x4BA00477
    assert j.scan(JtagTap.IR_USER, 4, ir=True) == 0b0001
    j.scan(0xA5, 8)
    assert tap.user == 0xA5 and j.scan(0, 8) == 0xA5
    j.scan(JtagTap.IR_BYPASS, 4, ir=True)
    assert j.scan(0b1011, 5) == 0b10110


def test_swd_dpidr_ctrl_stat_fault():
    dev, b = board()
    b.net("swclk", uo(1), push_pull=True)
    b.net("swdio", uio(0), push_pull=True)
    tgt = b.add(SwdTarget("swclk", "swdio"))
    h = SwdHost(dev, 0, uo(1), uio(0), hz=3_000_000)
    h.connect()
    assert tgt.mode == "swd"
    assert h.read(0x0) == (SwdHost.OK, 0x2BA01477, True)
    assert h.write(0x4, 0x50000000) == SwdHost.OK and tgt.ctrl == 0x50000000
    assert h.read(0x4) == (SwdHost.OK, 0x50000000, True)
    assert h.read(0x0, ap=1)[0] == SwdHost.FAULT
    assert b.conflicts == 0


def test_ps2_device_and_host():
    dev, b = board()
    for name, p in (("d0", uio(0)), ("c0", uio(1)), ("d1", uio(2)), ("c1", uio(3))):
        b.net(name, p)
    kbd = b.add(Ps2Keyboard("c1", "d1", half=2400))
    tx = Ps2Device(dev, 0, uio(0), uio(1))
    rx = Ps2Host(dev, 1, uio(0), uio(1))
    rx2 = Ps2Host(dev, 2, uio(2), uio(3))
    tx.send(b"\x1c")
    kbd.send(b"\x5a")
    assert rx.read(1) == [(0x1C, True, True, True)]
    assert rx2.read(1) == [(0x5A, True, True, True)]
    assert ps2_decode(b.trace["c0"], b.trace["d0"]) == [(0x1C, True, True, True)]


def test_can_frames_with_ack():
    bit = 120
    dev, b = board()
    b.net("can", [uio(0), uio(1)])
    node = b.add(CanNode("can", bit, ack=False))
    rx = CanRx(dev, 1, uio(0), uio(1), bitrate=500_000)
    tx = CanTx(dev, 0, uio(0), uio(0), bitrate=500_000)
    dev.wait(20 * bit)
    assert tx.send(0x123, b"\x11\x22\x33\x44\x55")
    assert rx.receive() == (0x123, b"\x11\x22\x33\x44\x55", True)
    dev.wait(15 * bit)
    node.send(0x7A5, b"\xde\xad")
    while node.busy():
        dev.wait(200)
    assert node.acked == [True]
    assert rx.receive() == (0x7A5, b"\xde\xad", True)
    frames = can_decode(b.trace["can"], bit)
    assert [(f["id"], f["ack"], f["crc_ok"], f["stuff_ok"], f["form_ok"]) for f in frames] == \
        [(0x123, True, True, True, True), (0x7A5, True, True, True, True)]


def test_usb_packets_full_and_low_speed():
    for speed in ("full", "low"):
        dev = Tessera()
        p = uo(2)
        rec = Recorder(dev.model, {"a": p, "b": p + 1})
        u = UsbTx(dev, 0, p, speed)
        u.token("IN", 0x70, 0x4)
        u.data(b"\xff" * 7, pid=0xB)
        dp, dm = (rec["a"], rec["b"]) if speed == "full" else (rec["b"], rec["a"])
        pk = usb_decode(dp, dm, u.bit, low_speed=speed == "low")
        assert [(x["name"], x["crc_ok"], x["eop_bits"]) for x in pk] == \
            [("IN", True, 2.0), ("DATA1", True, 2.0)]
        assert (pk[0]["addr"], pk[0]["endp"]) == (0x70, 0x4)


@pytest.mark.parametrize("p", [uo(2), uio(4)])            # uio pins need their outputs switched on
def test_10base_t_frame_and_link_pulses(p):
    dev = Tessera()
    rec = Recorder(dev.model, {"p": p, "n": p + 1})
    e = EthTx(dev, 0, p, nlp_interval=16_000)
    body = e.send(b"\xff" * 6, b"\x02\x00\x00\x00\x00\x01", 0x0806, b"tessera")
    dev.wait(40_000)
    frames, pulses = eth_decode(rec["p"], rec["n"])
    assert len(frames) == 1 and frames[0]["fcs_ok"] and frames[0]["frame"][:-4] == body
    assert frames[0]["tp_idl_bits"] == 2.5
    assert len(pulses) >= 2 and all(w == 6 for _, w in pulses)


def test_ps2_host_sends_commands():
    from tessera.decode import ps2_host_commands
    dev, b = board()
    b.net("d", uio(2))
    b.net("c", uio(3))
    kbd = b.add(Ps2Keyboard("c", "d", half=2400))
    h = Ps2Host(dev, 0, uio(2), uio(3))
    h.command(0xF2)                                       # read ID
    assert h.read(3) == [(0xFA, True, True, True), (0xAB, True, True, True), (0x83, True, True, True)]
    assert kbd.commands == [(0xF2, True, True)]
    assert ps2_host_commands(b.trace["c"], b.trace["d"]) == [(0xF2, True, True, True)]


def test_can_arbitration_inside_frames():
    bit = 120
    dev, b = board()
    b.net("can", [uio(0), uio(1), uio(2)])
    b.add(CanNode("can", bit, ack=False))
    CanRx(dev, 2, uio(0), uio(2), bitrate=500_000)
    for eng, ident, data, pin in ((0, 0x400, b"\xaa", uio(0)), (1, 0x0FF, b"\x55", uio(1))):
        dev.load(eng, CanTx.program_text(ident, data, bit))
        dev.configure(eng, **CanTx.regs(pin, pin, bit))
    dev.start(0b111, restart_mask=0b011)
    w = {0: [], 1: [], 2: []}
    for _ in range(3000):
        for e in (2, 0, 1):
            if dev.status(e)["rx_count"]:
                w[e].append(dev.pop(e))
        if all(w[e] and w[e][-1] != 2 for e in (0, 1)) and len(w[2]) >= 6:
            break
    assert CanTx.result(w[0]) == (True, 1) and CanTx.result(w[1]) == (True, 0)
    assert [CanRx.unpack(w[2][:3]), CanRx.unpack(w[2][3:6])] == [(0x0FF, b"\x55", True),
                                                                 (0x400, b"\xaa", True)]
    dev.wait(15 * bit)
    assert [f["id"] for f in can_decode(b.trace["can"], bit)] == [0x0FF, 0x400]


def test_can_idle_wait_sees_every_one_bit_pulse():
    """The bus is idle after 11 recessive bits. An ACK slot is one dominant bit, and a little less on
    a real bus: wherever it falls between two looks at the bus, the count must start again."""
    bit = 60

    class Pulse(Device):
        def __init__(self, start):
            super().__init__()
            self.start = start

        def clock(self, lv, now):
            self.drive["can"] = 0 if self.start <= now < self.start + bit - 2 else 1

    for phase in range(0, bit + 8, 3):
        dev, b = board()
        b.net("can", uio(0))
        dev.load(0, CanTx.program_text(0x123, b"", bit))
        dev.configure(0, **CanTx.regs(uio(0), uio(0), bit))
        start = b.now + 5 * bit + phase
        b.add(Pulse(start))
        dev.start(1)
        dev.wait(19 * bit)
        end = start + bit                              # a few clocks after the pulse
        gap = b.trace["can"][end:].index(0)            # recessive clocks before the frame starts
        assert gap >= 10 * bit, f"pulse at {phase}: started after {gap / bit:.1f} bits"


def test_usb_receive_full_and_low_speed():
    from tessera.devices import UsbHostDevice
    from tessera.protocols import UsbRx
    for speed, low in (("full", False), ("low", True)):
        dev, b = board()
        b.net("dp", ui(3), push_pull=True)
        b.net("dm", ui(4), push_pull=True)
        rx = UsbRx(dev, 0, ui(4) if low else ui(3), speed)
        h = b.add(UsbHostDevice("dp", "dm", rx.bit, low_speed=low, gap=20))
        h.send(0x9, 0x70, 0x4)
        p = rx.receive()
        assert (p["name"], p["addr"], p["endp"], p["crc_ok"]) == ("IN", 0x70, 0x4, True)
        h.send(0x3, data=bytes(range(8)))
        p = rx.receive()
        assert (p["name"], p["data"], p["crc_ok"]) == ("DATA0", bytes(range(8)), True)
        if not low:                  # a full-speed maximum packet streams through the RX FIFO
            big = bytes((7 * i + 3) & 0xFF for i in range(64))
            h.send(0xB, data=big)
            p = rx.receive()
            assert (p["name"], p["data"], p["crc_ok"]) == ("DATA1", big, True)


def test_usb_receiver_ends_every_packet():
    """Packets whose last bits are ones: the end of packet completes six of them, a stuff bit goes, and the
    frame ends with no bit left over. The receiver waited there for the next packet (1 Jan 2027, on the board)."""
    from tessera.decode import usb_packet_bits
    from tessera.protocols import UsbRx, UsbTx
    tails, todo = set(), []
    for addr in range(128):
        for endp in range(16):
            tail = tuple(usb_packet_bits(0xD, addr, endp)[-6:])
            if tail not in tails:
                tails.add(tail)
                todo.append((addr, endp))
    dev, b = board()
    b.net("j", [uo(1), ui(3)], push_pull=True)
    rx, tx = UsbRx(dev, 0, ui(3)), UsbTx(dev, 1, uo(1))
    tx.handshake()                                   # the line comes to rest: not checked
    dev.wait(40 * tx.bit)
    while dev.status(0)["rx_count"]:
        dev.pop(0)
    for addr, endp in todo:
        tx.token("SETUP", addr, endp)
        p = rx.receive()
        assert (p["name"], p["addr"], p["endp"], p["crc_ok"]) == ("SETUP", addr, endp, True)
    assert len(todo) >= 60


def test_cec_bytes_follow_without_waiting_for_the_host():
    from tessera.protocols.drawn import CecInitiator
    dev, b = board()
    tick = 150                                        # 20 times as fast as on a real wire

    class Tv(Device):
        """Address 0: acknowledges its own messages, and measures how long the line is low."""
        def __init__(self):
            super().__init__()
            self.prev, self.fall, self.lows, self.n, self.head, self.hold = 1, 0, [], 0, 0, 0

        def clock(self, lv, now):
            v = lv["cec"]
            if self.hold and now >= self.hold:
                self.drive["cec"], self.hold = None, 0
            if self.prev and not v:
                self.fall = now
                if self.n % 10 == 9 and self.head & 15 == 0:
                    self.drive["cec"], self.hold = 0, now + 30 * tick
            elif v and not self.prev:
                low = (now - self.fall) / tick
                self.lows.append(low)
                if low > 60:
                    self.n = self.head = 0
                else:
                    if self.n < 8:
                        self.head = self.head << 1 | (low < 20)
                    self.n += 1
            self.prev = v

    b.net("cec", uio(0), pull=1)
    tv = b.add(Tv())
    dev.t.clock_hz = tick * 20_000
    cec = CecInitiator(dev, 1, uio(0))
    assert cec.send([0x40, 0x82, 0x10, 0x00])
    assert not cec.send([0x45, 0x8F, 0x11, 0x22])     # nobody at address 5: given up after one byte
    assert cec.send([0x40, 0x04])
    assert len(tv.lows) == (1 + 40) + (1 + 10) + (1 + 20)
    assert all(min(abs(x - w) for w in (12, 30, 74)) < 0.2 for x in tv.lows), tv.lows


@pytest.mark.parametrize("speed", ("low", "full"))
def test_usb_data_packet_without_data_has_its_crc(speed):
    from tessera.protocols import UsbRx, UsbTx
    dev, b = board()
    b.net("j", [uo(1), ui(3)], push_pull=True)
    rx, tx = UsbRx(dev, 0, ui(3), speed), UsbTx(dev, 1, uo(1), speed)
    tx.handshake()                                   # the line comes to rest: not checked
    dev.wait(40 * tx.bit)
    while dev.status(0)["rx_count"]:
        dev.pop(0)
    for data in (b"", b"\x01", b""):
        tx.data(data)
        p = rx.receive()
        assert (p["name"], p["data"], p["crc_ok"]) == ("DATA0", data, True)


@pytest.mark.parametrize("inverted", (False, True))
def test_10base_t_receive_and_loopback(inverted):
    from tessera.devices import EthPhy
    from tessera.protocols import EthRx
    dev, b = board()
    b.net("rd", ui(3), push_pull=True)
    phy = b.add(EthPhy("rd", inverted=inverted))
    rx = EthRx(dev, 0, ui(3), inverted=inverted)
    frame = EthTx.frame_bytes(b"\x02\x11\x22\x33\x44\x55", b"\x02\x00\x00\x00\x00\x01", 0x0800,
                              b"hello")
    phy.send(frame)
    r = rx.receive()
    assert (r["dst"], r["src"], r["ethertype"], r["length"], r["fcs_ok"]) == \
        (frame[:6], frame[6:12], 0x0800, 64, True)
    assert r["head"][:60] == frame[:60]          # the whole frame, FCS in the last 4 bytes
    phy.send(frame, corrupt=True)
    assert rx.receive()["fcs_ok"] is False
    dev2, b2 = board()
    b2.net("p", [uo(2), ui(3)])
    rx2 = EthRx(dev2, 0, ui(3))
    body = EthTx(dev2, 1, uo(2)).send(b"\x02" * 6, b"\x02\x00\x00\x00\x00\x01", 0x0806, b"x")
    r = rx2.receive()
    assert (r["dst"], r["ethertype"], r["length"], r["fcs_ok"]) == (body[:6], 0x0806, 64, True)
    assert r["head"][:len(body)] == body


def test_quad_link_and_whole_ethernet_frames():
    """Quad host link (VERSION 5): 104 clocks per access instead of 344, enough to stream
    whole 10BASE-T frames (3 bytes per word, ~13.3 Mbit/s of words) through the RX FIFO."""
    from tessera.devices import EthPhy
    from tessera.protocols import EthRx
    dev, b = board()
    assert dev.info()["quad_link"]
    b.net("rd", ui(3), push_pull=True)
    phy = b.add(EthPhy("rd"))
    dev.set_quad(True)
    assert dev.t.access_clocks == 104
    rx = EthRx(dev, 0, ui(3), whole=True)
    for n in (46, 300, 1500):                      # minimum, medium and maximum payload
        payload = bytes((5 * i + n) & 0xFF for i in range(n))
        frame = EthTx.frame_bytes(b"\x02\x11\x22\x33\x44\x55", b"\x02\x00\x00\x00\x00\x01",
                                  0x0800, payload)
        phy.send(frame)
        r = rx.receive()
        assert (r["fcs_ok"], r["length"], r["head"][:len(frame)]) == (True, len(frame) + 4, frame)
    phy.send(frame, corrupt=True)
    assert rx.receive()["fcs_ok"] is False
