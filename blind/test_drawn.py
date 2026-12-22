# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""The eight drawn protocols on the chip's Verilog, at their real speed, read by sigrok's own decoders.
Every protocol runs twice: as it is, and with one line of its program broken, which the same check must
refuse.    ./build.sh && PYTHONPATH=../sdk pytest test_drawn.py"""
import os

import pytest

import tessera.asm
from parts import CecFollower, Codec, Eeprom93c46, IecListener
from rtl import RtlTransport, sigrok
from tessera import Tessera
from tessera.protocols import (Ac97Controller, AudTrace, CecInitiator, IecController, Microwire, MorseKeyer,
                               SpdifTone, UsbPd)
from tessera.regs import ui, uio, uo

PROGRAMS = os.path.join(os.path.dirname(tessera.asm.__file__), "programs")


class Broken(Tessera):
    """A Tessera that changes one line of one program while loading it."""

    def __init__(self, transport, program, old, new):
        super().__init__(transport)
        self.edit = program, old, new

    def load(self, eng, program, **defines):
        name, old, new = self.edit
        if program == name:
            text = open(os.path.join(PROGRAMS, name)).read()
            assert text.count(old) == 1, f"{name}: {old!r}"
            program = text.replace(old, new)
        return super().load(eng, program, **defines)


def chip(broken=None, hz=60_000_000):
    t = RtlTransport(hz)
    return t, (Broken(t, *broken) if broken else Tessera(t))


def both(check, *edit):
    """The check passes on the real program and fails on the broken one."""
    check(None)
    with pytest.raises((AssertionError, TimeoutError, tessera.device.TesseraError)):
        check(edit)


def test_spdif():
    samples = [(k * 997 % 65536, 65535 - k * 331) for k in range(48)]
    status = bytes(range(1, 25))

    def check(broken):
        t, dev = chip(broken, hz=61_440_000)
        t.log.clear()
        SpdifTone(dev, 1, uo(2), samples, status=status)
        t.tick(1280 * 400)                                   # 400 frames, two blocks
        # sigrok takes the time from the start of the recording to its second edge for a pulse, so the
        # recording starts at the first 1 bit (two short pulses)
        e = [n for (n, lv), (_, pv) in zip(t.log[1:], t.log) if (lv ^ pv) >> uo(2) & 1]
        start = next(a for a, b, c in zip(e[8:], e[9:], e[10:]) if b - a == c - b == 10)
        read = lambda cls: sigrok(t.log, t.now, {"data": uo(2)}, "spdif", classes=cls, start=start, hz=61.44e6,   # noqa: E731
                                  name="spdif")
        kinds = [m[-1] for m in read("preamble")]
        k0 = kinds.index("B")
        assert kinds[k0:k0 + 384] == ["B", "W"] + ["M", "W"] * 191 and kinds[k0 + 384:][:1] in ([], ["B"])
        audio = [int(a.split()[1], 16) for a in read("samples")][k0:]
        want = [v << 8 for k in range(192) for v in samples[k % 48]]
        assert audio[:384] == want
        c = [int(a[-1]) for a in read("chan_stat")][k0:k0 + 384]
        assert c == [status[k // 2 // 8] >> (k // 2 % 8) & 1 for k in range(384)]
        p = [int(a[-1]) for a in read("parity")][k0:k0 + 384]
        assert p == [(bin(w).count("1") + b) & 1 for w, b in zip(want, c)]
    both(check, "spdif/tone.tas", "out crc, 27", "out crc, 26")


def test_aud():
    path = [0x00001000, 0x00001004, 0x00001048, 0x0000104C, 0x00012340, 0xFFFF8000, 0xFFFF8000, 0x00000000]

    def check(broken):
        t, dev = chip(broken)
        aud = AudTrace(dev, 2, uo(1), uo(6))
        t.tick(100)
        start = t.now
        for a in path:
            aud.branch(a)
        t.tick(500)
        pins = {"audck": uo(6), "naudsync": uo(5), "audata3": uo(4), "audata2": uo(3), "audata1": uo(2), "audata0": uo(1)}
        assert [int(a, 16) for a in sigrok(t.log, t.now, pins, "aud", start=start)] == path
        edges = [n for (n, lv), (_, pv) in zip(t.log[1:], t.log) if (lv ^ pv) >> uo(6) & 1 and n > start]
        assert {b - a for a, b in zip(edges, edges[1:])} == {4}          # AUDCK never stops
    both(check, "aud/trace.tas", "set y, 3                side 0 [1]", "set y, 2                side 0 [1]")


def test_morse():
    text = "CQ DE TESSERA 73 = TEST?"

    def check(broken):
        t, dev = chip(broken)
        MorseKeyer(dev, 0, uo(1), wpm=600).send(text)                    # 2 ms dots, to keep the run short
        t.tick(60_000 * 2 * 80)
        got = sigrok(t.log, t.now, {"data": uo(1)}, "morse", "timeunit=0.002", classes="word", every=600)
        assert " ".join(got).upper() == text
        assert not [u for u in sigrok(t.log, t.now, {"data": uo(1)}, "morse", "timeunit=0.002", classes="units",
                                      every=600) if "!!" in u]
        e = [n for (n, lv), (_, pv) in zip(t.log[1:], t.log) if (lv ^ pv) >> uo(1) & 1]
        units = [(b - a) / 120_000 for a, b in zip(e, e[1:])]
        assert {round(u) for u in units} == {1, 3, 7} and max(abs(u - round(u)) for u in units) < 0.001
    both(check, "morse/keyer.tas", "        set y, 2\non: ", "        set y, 3\non: ")


def test_ac97():
    def check(broken):
        t, dev = chip(broken)
        codec = t.add(Codec(uo(1), uo(2), ui(3), ui(4)))
        ac = Ac97Controller(dev, uo(1), uo(2), ui(3), ui(4))
        w, r = ac.write_register, ac.read_register
        audio = [{3: 0x12340 + k, 4: 0xEDCB0 - k} for k in range(8)]
        t.tick(1000)
        ac.play([{**w(0x02, 0x0808), **audio[0]}, {**w(0x18, 0x1234), **audio[1]}, {**w(0x2C, 0xBB80), **audio[2]},
                 {**r(0x18), **audio[3]}, audio[4], {**r(0x2C), **audio[5]}, audio[6], audio[7]])
        t.tick(3 * 1250)
        start = t.now
        t.tick(18 * 1250)
        pins = {"sync": uo(1), "clk": ui(3), "out": uo(2), "in": ui(4)}
        read = lambda c: sigrok(t.log, t.now, pins, "ac97", classes=c, start=start, name="ac97")     # noqa: E731
        assert read("error") == [] and read("warning") == []
        left, right = ([int(v, 16) for v in read(f"slot-out-0{s}")] for s in (3, 4))
        k0 = left[0] - 0x12340
        assert left == [0x12340 + (k0 + k) % 8 for k in range(len(left))] and len(left) >= 16
        assert right == [0xEDCB0 - (k0 + k) % 8 for k in range(len(right))]
        data = read("slot-out-cmd-data")
        assert {0x0808, 0x1234, 0xBB80} == {int(d[6:], 16) for d in data}
        assert {"DATA: 1234", "DATA: bb80"} == set(read("slot-in-sts-data"))
        assert codec.regs == {0x02: 0x0808, 0x18: 0x1234, 0x2C: 0xBB80}
        assert codec.setup * 16.7 >= 10 and codec.hold * 16.7 >= 10       # ns, AC'97 needs 10 and 10
        dev.flush(4)
        got = [ac.read_status() for _ in range(60)]
        assert set(got) == {(0x18, 0x1234), (0x2C, 0xBB80)}
        return codec.setup * 16.7, codec.hold * 16.7
    both(check, "ac97/link.tas", "bit:    wait 1 pin 0", "bit:    wait 0 pin 0")


def test_microwire():
    def check(broken):
        t, dev = chip(broken)
        rom = t.add(Eeprom93c46(uo(1), uo(2), uo(3), ui(3)))
        mw = Microwire(dev, 0, uo(1), uo(2), uo(3), ui(3))
        start = t.now
        mw.write_enable()
        mw.write(5, 0xBEEF)
        assert mw.read(5, wait_ready=True) == 0xBEEF
        mw.write(63, 0x1234)
        assert mw.read(63, wait_ready=True) == 0x1234 and mw.read(6) == 0xFFFF
        assert rom.mem[5] == 0xBEEF and rom.mem[63] == 0x1234
        t.tick(200)
        pins = {"cs": uo(1), "sk": uo(2), "si": uo(3), "so": ui(3)}
        read = lambda c: sigrok(t.log, t.now, pins, "microwire", classes=c, start=start)     # noqa: E731
        assert read("warning") == [] and len(read("start-bit")) == 6
        si, so = ("".join(b[-1] for b in read(c)) for c in ("si-bit", "so-bit"))
        want = ["00110000", "01000101" + f"{0xBEEF:016b}", "10000101", "01111111" + f"{0x1234:016b}", "10111111", "10000110"]
        n = 0
        for w, data in zip(want, (None, None, 0xBEEF, None, 0x1234, 0xFFFF)):
            assert si[n:n + len(w)] == w
            n += len(w)
            if data is not None:
                assert so[n:n + 16] == f"{data:016b}"
                n += 16
        assert n == len(si)
        assert read("status-check-busy") and read("status-check-ready")
    both(check, "microwire/host.tas", "sub y, 1                side 0", "sub y, 2                side 0")


def test_usb_power_delivery():
    # source capabilities (5 V 3 A, 9 V 2 A), a request for the second, accept, power ready
    pdo = [0x0A01912C, 0x0002D0C8]
    rdo = 2 << 28 | 200 << 10 | 200

    def check(broken):
        t, dev = chip(broken)
        pd = UsbPd(dev, 1, uio(3))
        pd.send(pd.header(1, 2, 0), pdo)
        pd.send(pd.header(2, 1, 0, source=False, dfp=False), [rdo])
        pd.send(pd.header(3, 0, 1))
        pd.send(pd.header(6, 0, 2))
        t.tick(200_000)
        read = lambda c: sigrok(t.log, t.now, {"cc1": uio(3)}, "usb_power_delivery", classes=c, name="usbpd")   # noqa: E731
        assert read("warnings") == []                                    # it checks the CRC and the end of packet
        assert read("sop") == ["SOP"] * 4 and read("eop") == ["EOP"] * 4
        assert read("src") == ["(r2) SRC/DFP[0]: SOURCE CAP", "(r2) SRC/DFP[1]: ACCEPT", "(r2) SRC/DFP[2]: PS RDY"] \
            or read("src") == ["(r2) SRC[0]: SOURCE CAP", "(r2) SRC[1]: ACCEPT", "(r2) SRC[2]: PS RDY"]
        assert read("snk") == ["(r2) SNK[0]: REQUEST"]
        assert [int(d.split("]")[1], 16) for d in read("data")] == pdo + [rdo]
        assert [p.split("] ", 1)[1][:16] for p in read("payload")][:2] == ["[Fixed] 5V 3A (1", "[Fixed] 9V 2A (1"]
    both(check, "usbpd/tx.tas", "0x12,0x13,0x16,0x17", "0x12,0x13,0x16,0x1A")


def test_iec():
    def check(broken):
        t, dev = chip(broken)
        atn, clk, data = uio(0), uio(1), uio(2)
        drive = t.add(IecListener(atn, clk, data, 8))
        t.add(IecListener(atn, clk, data, 9))                            # another drive on the same bus
        iec = IecController(dev, 2, atn, data)
        t.tick(10_000)
        iec.write(8, 15, b"I0:\r")
        t.tick(60_000)
        assert drive.log == [("command", 0x28, False), ("command", 0x6F, False), ("data", 0x49, False), ("data", 0x30, False),
                             ("data", 0x3A, False), ("data", 0x0D, True), ("command", 0x3F, False)]
        pins = {"data": data, "clk": clk, "atn": atn}
        read = lambda c: sigrok(t.log, t.now, pins, "iec", classes=c, every=60)      # noqa: E731
        assert read("items") == ["28", "6F", "49", "30", "3A", "0D", "3F"]
        assert read("gpib") == ["L8", "R?", "I", "0", ":", "CR", "UNL"]
        assert [e.strip() for e in read("eoi")] == ["", "", "", "", "", "EOI", ""]
    both(check, "iec/controller.tas", "set y, 7                side 1", "set y, 6                side 1")


def test_cec():
    def check(broken):
        t, dev = chip(broken)
        tv = t.add(CecFollower(uio(4), 0))
        cec = CecInitiator(dev, 0, uio(4))
        assert cec.send([0x40, 0x04])                                    # player to TV: image view on
        assert cec.send([0x4F, 0x82, 0x10, 0x00])                        # to all: active source 1.0.0.0
        assert not cec.send([0x45, 0x8F])                                # nobody at address 5: no acknowledge
        t.tick(300_000)
        assert tv.messages[:2] == [b"\x40\x04", b"\x4f\x82\x10\x00"] and tv.errors == []
        read = lambda c: sigrok(t.log, t.now, {"cec": uio(4)}, "cec", classes=c, every=60)       # noqa: E731
        assert read("frames")[:2] == ["40:04", "4f:82:10:00"]
        s = read("sections")
        assert s[0] == "HDR: Playback_1, TV | OPC: IMAGE_VIEW_ON | R: ACK"
        assert s[1].startswith("HDR: Playback_1, Broadcast | OPC: ACTIVE_SOURCE | OPS: 0x10, 0x00 | R: ")
        assert read("warnings") == []
    both(check, "cec/initiator.tas", "set y, 11               ; 0.6 ms", "set y, 17               ; 0.6 ms")
