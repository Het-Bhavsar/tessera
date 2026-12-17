# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""SDK drivers for I2C read, SPI target, JTAG, SWD, PS/2, CAN frames, USB packets and
10BASE-T, run on the whole-chip model against the device models in tessera.devices and
checked by the independent decoders in tessera.decode (the same models and decoders the RTL
tests in test/test_new_protocols.py use)."""

from tessera import Tessera
from tessera.bench import Bench, attach_model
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


def test_spi_target_modes_0_and_2():
    for mode in (0, 2):
        dev, b = board()
        mosi, sck, cs, miso = ui(3), ui(4), ui(5), uo(1)
        for name, p in (("mosi", mosi), ("sck", sck), ("cs", cs), ("miso", miso)):
            b.net(name, p, push_pull=True)
        h = b.add(SpiHostDevice("sck", "cs", "mosi", "miso", half=12, cpol=mode >> 1))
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


def test_10base_t_frame_and_link_pulses():
    dev = Tessera()
    p = uo(2)
    rec = Recorder(dev.model, {"p": p, "n": p + 1})
    e = EthTx(dev, 0, p, nlp_interval=16_000)
    body = e.send(b"\xff" * 6, b"\x02\x00\x00\x00\x00\x01", 0x0806, b"tessera")
    dev.wait(40_000)
    frames, pulses = eth_decode(rec["p"], rec["n"])
    assert len(frames) == 1 and frames[0]["fcs_ok"] and frames[0]["frame"][:-4] == body
    assert frames[0]["tp_idl_bits"] == 2.5
    assert len(pulses) >= 2 and all(w == 6 for _, w in pulses)
