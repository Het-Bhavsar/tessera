# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Protocols added on 21 Dec 2026 as firmware only: MIDI, LIN, Modbus RTU, SMBus with PEC, I2S,
MDIO, Wiegand and DHT22, run on the whole-chip model. The far end of every wire is a device
model in tessera.devices, written from the protocol's description, with its own parity,
checksum and CRC code. Wiegand and DHT22 run with their times divided (scale) to keep this
suite short; the Verilog tests run them at full length."""

from tessera import Tessera
from tessera.bench import Bench, attach_model
from tessera.devices import (Dht22Sensor, I2sReceiver, LinSlave, MdioPhy, ModbusSlave,
                             SerialDevice, SmbusDevice, WiegandController, crc8_smbus_ref)
from tessera.protocols import (Dht22, I2sTx, LinMaster, Mdio, MidiIn, MidiOut, Modbus, SmBus,
                               WiegandTx, midi_messages, wiegand26)
from tessera.regs import ui, uio, uo


def board():
    dev = Tessera()
    return dev, attach_model(Bench(), dev.model)


def test_midi_out_and_in():
    dev, b = board()
    b.net("out", uo(1), push_pull=True)
    b.net("in", ui(3))
    synth = b.add(SerialDevice(rx="out", bit=1920))
    keys = b.add(SerialDevice(tx="in", bit=1920))
    out = MidiOut(dev, 0, uo(1))
    inp = MidiIn(dev, 1, ui(3))
    out.note_on(0, 60, 100)
    out.control(1, 7, 127)
    out.note_off(0, 60)
    # a keyboard playing into the chip: running status and a clock byte in the middle
    keys.send(bytes([0x92, 64, 90, 0xF8, 67, 80]), at=b.now + 200)
    got = inp.messages(6)
    assert got == [(0x92, 64, 90), (0xF8,), (0x92, 67, 80)]
    for _ in range(40):
        dev.status(0)
    assert midi_messages(synth.data()) == [(0x90, 60, 100), (0xB1, 7, 127), (0x80, 60, 0)]
    assert synth.errors == []


def test_lin_publish_and_subscribe():
    dev, b = board()
    b.net("lin", [uo(1), ui(3)])
    bit = dev.clocks(19200)
    node = b.add(LinSlave("lin", bit, publish={0x11: b"\x12\x34"}, subscribe={0x22: 2}))
    lin = LinMaster(dev, 0, 1, uo(1), ui(3), baud=19200)
    assert lin.publish(0x22, b"\xa5\x5a") == (0x22, b"\xa5\x5a", True)
    assert node.frames == [(0x22, b"\xa5\x5a", True)]
    assert lin.subscribe(0x11, 2) == (0x11, b"\x12\x34", True)
    assert node.headers == [0x22, 0x11] and node.errors == []
    assert [n for _, n in node.breaks] == [13 * bit, 13 * bit], node.breaks


def test_modbus_rtu_read_and_write():
    dev, b = board()
    b.net("tx", uo(1), push_pull=True)
    b.net("rx", ui(3))
    bit = dev.clocks(115200)
    unit = b.add(ModbusSlave("tx", "rx", bit, addr=0x11, registers={0x6B: 0xAE41, 0x6C: 0x5652}))
    mb = Modbus(dev, 0, 1, uo(1), ui(3), baud=115200)
    assert mb.read_holding(0x11, 0x6B, 2) == [0xAE41, 0x5652]
    assert mb.write_single(0x11, 0x01, 0x0003) and unit.reg[1] == 3
    ans, ok = mb.request(bytes([0x11, 0x2B]))               # a function the unit does not have
    assert ok and ans == bytes([0x11, 0xAB, 1])
    assert unit.bad_crc == 0 and unit.errors == [] and len(unit.requests) == 3


def test_smbus_with_pec():
    dev, b = board()
    b.net("sda", uio(0))
    b.net("scl", uio(1))
    mem = bytearray(256)
    mem[0x10:0x12] = b"\x7b\x2a"
    d = b.add(SmbusDevice("sda", "scl", 0x2C, mem=mem, read_len=2))
    sm = SmBus(dev, 0, 1, uio(0), uio(1), hz=400_000)
    assert sm.read_data(0x2C, 0x10, 2) == (b"\x7b\x2a", True)
    assert sm.write_byte_data(0x2C, 0x20, 0x99)
    assert d.pec_ok == [True] and d.mem[0x20] == 0x99
    w = d.bytes_written()[-4:]
    assert w[-1] == crc8_smbus_ref(w[:-1])


def test_i2s_goes_to_the_usb_bridge_in_one_command():
    """One USB round trip per word would starve the 2-word FIFO and pause the audio."""
    dev = Tessera()
    i2s, sent = I2sTx(dev, 0, uo(1), uo(2), half=10), []
    dev.t.push_words = lambda eng, words: sent.append((eng, list(words)))
    i2s.write([(1, 2), (3, 4)])
    assert sent == [(0, [1, 2, 3, 4])]


def test_i2s_stereo_frames():
    dev, b = board()
    b.net("sd", uo(1), push_pull=True)
    b.net("bclk", uo(2), push_pull=True)
    b.net("ws", uo(3), push_pull=True)
    dac = b.add(I2sReceiver("bclk", "ws", "sd"))
    i2s = I2sTx(dev, 0, uo(1), uo(2), half=10)
    frames = [(0x80000001, 0x7FFFFFFE), (0x12345678, 0x9ABCDEF0), (0xFFFFFF00, 0x000000FF),
              (0xDEADBEEF, 0x00C0FFEE)]
    # A receiver finds the start of a word from a WS edge, so it cannot see the very first
    # left word after power-up: send one frame of silence first, as audio sources do.
    i2s.write([(0, 0)] + frames + [(0, 0)])
    for _ in range(30):
        dev.status(0)
    n = len(frames)
    assert dac.left[:n] == [f[0] for f in frames]
    assert dac.right[:n + 1] == [0] + [f[1] for f in frames]
    assert dac.errors == [] and set(dac.halves[4:4 + 64 * 2 * n]) == {10}
    assert i2s.sample_rate == 46875


def test_mdio_read_and_write():
    dev, b = board()
    b.net("mdc", uo(1), push_pull=True)
    b.net("mdio", uio(0))
    phy = b.add(MdioPhy("mdc", "mdio", addr=0x05, regs={2: 0x0022, 3: 0x1622}))
    m = Mdio(dev, 0, uo(1), uio(0))
    assert m.read(5, 2) == 0x0022 and m.read(5, 3) == 0x1622
    m.write(5, 0, 0x1200)
    assert phy.regs[0] == 0x1200 and m.read(5, 0) == 0x1200
    assert m.read(7, 2) is None                              # nobody at address 7
    assert phy.log == [("r", 2, 0x0022), ("r", 3, 0x1622), ("w", 0, 0x1200), ("r", 0, 0x1200)]


def test_wiegand_26_bits():
    dev, b = board()
    b.net("d0", uo(1), push_pull=True)
    b.net("d1", uo(2), push_pull=True)
    ctl = b.add(WiegandController("d0", "d1", scale=20))
    w = WiegandTx(dev, 0, uo(1), scale=20)
    for fac, card in ((0x5A, 0xC33C), (1, 2)):
        w.send(wiegand26(fac, card))
        for _ in range(400):
            if len(ctl.bits) % 26 == 0 and ctl.bits and len(ctl.bits) // 26 == (1 if fac == 0x5A else 2):
                break
            dev.status(0)
        assert ctl.code26() == (fac, card, True)
    assert ctl.errors == [] and len(ctl.bits) == 52


def test_dht22_reading():
    dev, b = board()
    b.net("dq", uio(0))
    s = b.add(Dht22Sensor("dq", humidity=65.2, temp_c=-10.1, scale=10))
    d = Dht22(dev, 0, uio(0), scale=10)
    assert d.read() == (65.2, -10.1, True)
    assert d.read() == (65.2, -10.1, True)
    assert len(s.starts) == 2 and all(n >= 12000 for n in s.starts)
