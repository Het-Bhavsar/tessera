# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Demos for the logic analyzer (1 Jan 2027): what the chip sends as a JTAG, SWD, 1-Wire, Microwire and HDMI-CEC
host, as a Morse keyer, a USB Power Delivery source and an S/PDIF source. No device is on the wires, so these
show the sending side only. Same rule as demos.py: the capture is checked by a device model or a decoder written
here from the protocol's definition, never by Tessera's tables or programs."""

import os
import sys
import zlib

from tessera.devices import JtagTap, OneWireDevice, SwdTarget
from tessera.protocols import JtagHost, OneWire, SwdHost
from tessera.protocols.drawn import CecInitiator, Microwire, MorseKeyer, SpdifTone, UsbPd
from tessera.regs import ui, uio, uo

from demos import demo
from demos_more import replay_nets

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "blind"))
import parts  # noqa: E402  (device models written without our programs)

WIRE, PULL_UP = uio(0), "a 4.7 kOhm pull-up to 3.3 V on uio[0]"


def slowly(demo, dev, ctx, driver, *args, **kw):
    """Start a slow protocol; on the chip model 20 times as fast, which keeps CI short."""
    demo.hz = ctx.clock_hz // (20 if ctx.model else 1)
    demo.seconds = type(demo).seconds / (20 if ctx.model else 1)
    dev.t.clock_hz = demo.hz
    try:
        return driver(dev, *args, **kw)
    finally:
        dev.t.clock_hz = ctx.clock_hz


def runs(samples):
    """Lengths of the levels between the first and the last edge, in chip clocks."""
    e = [k for k in range(1, len(samples)) if samples[k] != samples[k - 1]]
    return [b - a for a, b in zip(e, e[1:])]


def replay_part(part, sig, pins):
    """Feed captured lines through a model of blind/parts.py. pins: {signal name: bit in its level word}."""
    names, old = list(pins), None
    for now in range(min(len(sig[n]) for n in names)):
        lv = sum(sig[n][now] << pins[n] for n in names)
        if old is not None and (lv != old or (part.wake is not None and now >= part.wake)):
            if part.wake is not None and now >= part.wake:
                part.wake = None
            part.change(now, lv, old)
        old = lv
    return part


@demo("jtag", {"tck": uo(1), "tdi": uo(2), "tms": uo(3)}, 0.002,
      needs="jumper uo[2] to ui[6]: TDO then repeats TDI, so the sampling of TDO is checked too")
class Jtag:
    def prepare(self, dev, ctx):
        if ctx.model:
            ctx.bench.net("loop", [uo(2), ui(6)], push_pull=True)
        self.j = JtagHost(dev, 0, tck=uo(1), tms=uo(3), tdi=uo(2), tdo=ui(6), hz=2_000_000)

    def go(self, dev, ctx):
        self.j.reset()
        self.j.scan(JtagTap.IR_USER, 4, ir=True)
        self.back = self.j.scan(0xA6, 8)
        return 0xA6

    def check(self, sig, ctx, want):
        tap = replay_nets(JtagTap("tck", "tms", "tdi", "tdo"), sig)
        ok = (tap.ir, tap.user, self.back) == (JtagTap.IR_USER, want, want) and tap.state == "RTI"
        return ok, (f"TAP model on the capture: instruction {tap.ir:#x}, its 8-bit register {tap.user:#x}, "
                    f"ends in {tap.state}; TDO read back {self.back:#x}")


@demo("swd", {"clk": uo(1), "dio": WIRE}, 0.002, needs=PULL_UP)
class Swd:
    def prepare(self, dev, ctx):
        if ctx.model:
            ctx.bench.net("dio", WIRE, pull=1)
        self.s = SwdHost(dev, 0, uo(1), WIRE, hz=2_000_000)

    def go(self, dev, ctx):
        self.s.connect()
        self.ack, _, _ = self.s.read(0)
        return ["jtag-to-swd", ("r", 0, 0x2BA01477)]

    def check(self, sig, ctx, want):
        t = replay_nets(SwdTarget("clk", "dio"), sig)
        return t.log[:2] == want and self.ack == 7, (f"target model on the capture: {t.log[:2]}; with no target the "
                                                    f"host read ACK {self.ack} (7 = nobody)")


@demo("onewire", {"dq": WIRE}, 0.004, needs=PULL_UP)
class OneWireHost:
    def prepare(self, dev, ctx):
        if ctx.model:
            ctx.bench.net("dq", WIRE, pull=1)
        self.w = OneWire(dev, 0, WIRE)

    def go(self, dev, ctx):
        self.presence, _, _ = self.w.transaction(b"\xcc\x44")
        return [("rom", 0xCC), ("func", 0x44)]

    def check(self, sig, ctx, want):
        d = replay_nets(OneWireDevice("dq", clock_hz=ctx.clock_hz), sig)
        ok = d.log == want and d.resets == 1 and not d.errors and not self.presence
        return ok, f"device model on the capture: {d.resets} reset, {d.log}; presence seen: {self.presence} (nobody there)"


@demo("microwire", {"cs": uo(1), "si": uo(2), "sk": uo(3)}, 0.002)
class MicrowireHost:
    def prepare(self, dev, ctx):
        self.m = Microwire(dev, 0, uo(1), uo(3), uo(2), ui(6))

    def go(self, dev, ctx):
        self.m.write_enable()
        self.m.write(5, 0xBEEF)
        return 0xBEEF

    def check(self, sig, ctx, want):
        rom = replay_part(parts.Eeprom93c46(0, 1, 2, 3), sig, {"cs": 0, "sk": 1, "si": 2})
        ok = rom.mem[5] == want and rom.mem.count(0xFFFF) == 63
        return ok, f"93C46 model on the capture: writes enabled {rom.enabled}, word 5 = {rom.mem[5]:#x}, the other 63 untouched"


@demo("hdmi_cec", {"cec": WIRE}, 0.060, needs=PULL_UP)
class Cec:
    def prepare(self, dev, ctx):
        if ctx.model:
            ctx.bench.net("cec", WIRE, pull=1)
        self.c = slowly(self, dev, ctx, CecInitiator, 0, WIRE)

    def go(self, dev, ctx):
        self.sent = self.c.send([0x4F, 0x36])           # to all: standby. Nobody has to acknowledge a broadcast
        return [b"\x4f\x36"]

    def check(self, sig, ctx, want):
        parts.CLK = self.hz                             # the model counts time in chip clocks
        tv = replay_part(parts.CecFollower(0, 0), sig, {"cec": 0})
        return tv.messages == want and not tv.errors and self.sent, (f"follower model on the capture: "
                                                                     f"{[m.hex(':') for m in tv.messages]}, timing errors {tv.errors}")


@demo("morse", {"key": uo(1)}, 0.080)
class Morse:
    CODE = {"...": "S", "---": "O", "--...": "7", "...--": "3"}

    def prepare(self, dev, ctx):
        self.k = slowly(self, dev, ctx, MorseKeyer, 0, uo(1), wpm=1200)    # dots of 1 ms

    def go(self, dev, ctx):
        self.k.send("SOS 73")
        return "SOS 73"

    def check(self, sig, ctx, want):
        units = [n / (self.hz / 1000) for n in runs(sig["key"])]
        off = max((abs(u - round(u)) for u in units), default=1)
        text, code = "", ""
        for k, u in enumerate(units + [3]):
            if k % 2 == 0:
                code += {1: ".", 3: "-"}.get(round(u), "?")
            elif round(u) > 1:
                text, code = text + self.CODE.get(code, "?") + (" " if round(u) == 7 else ""), ""
        return text == want and off < 0.01, f"read {text!r}; every length within {off:.4f} of a dot"


@demo("usb_pd", {"cc": uo(1)}, 0.004, needs="logic levels only: a real CC line needs a driver")
class UsbPowerDelivery:
    NIBBLE = ("11110 01001 10100 10101 01010 01011 01110 01111 10010 10011 10110 10111 11010 11011 11100 11101").split()
    PDO = [0x0A01912C, 0x0002D0C8]                      # 5 V 3 A, 9 V 2 A

    def prepare(self, dev, ctx):
        self.pd = UsbPd(dev, 1, uo(1))

    def go(self, dev, ctx):
        self.pd.send(self.pd.header(1, 2, 0), self.PDO)
        # header: source capabilities, data role DFP, revision 2, power role source, 2 objects
        return (1 | 1 << 5 | 1 << 6 | 1 << 8 | 2 << 12).to_bytes(2, "little") + b"".join(
            o.to_bytes(4, "little") for o in self.PDO)

    def check(self, sig, ctx, want):
        half, bits, short = ctx.clock_hz / 600_000, "", False
        for n in runs(sig["cc"]):                       # a 1 has an edge in the middle of the bit, a 0 has none
            if round(n / half) == 2:
                bits, short = bits + "0", False
            elif short:
                bits, short = bits + "1", False
            else:
                short = True
        sync1, sync2, eop = "00011", "10001", "10110"   # first bit on the wire first
        at = bits.find(sync1 * 3 + sync2)
        sym = [bits[k:k + 5] for k in range(at + 20, len(bits) - 4, 5)]
        codes = {c[::-1]: v for v, c in enumerate(self.NIBBLE)}
        nib = []
        for c in sym:
            if c not in codes:
                break
            nib.append(codes[c])
        data = bytes(a | b << 4 for a, b in zip(nib[::2], nib[1::2]))
        ended = len(sym) > len(nib) and sym[len(nib)] == eop
        crc = zlib.crc32(data[:-4]) == int.from_bytes(data[-4:], "little")
        ok = at >= 60 and ended and crc and data[:-4] == want
        return ok, f"{at} preamble bits, SOP, {data[:-4].hex()}, CRC {'right' if crc else 'wrong'}, EOP {ended}"


@demo("spdif", {"line": uo(1)}, 0.003)
class Spdif:
    SAMPLES = [(k * 997 % 65536, 65535 - k * 331) for k in range(48)]
    START = {(3, 1, 1, 3): "B", (3, 3, 1, 1): "M", (3, 2, 1, 2): "W"}

    def prepare(self, dev, ctx):
        pass

    def go(self, dev, ctx):
        SpdifTone(dev, 1, uo(1), self.SAMPLES)
        dev.wait(int(0.003 * ctx.clock_hz))
        dev.stop(0b010)
        return [v for pair in self.SAMPLES for v in pair]

    def check(self, sig, ctx, want):
        r = [round(n / 10) for n in runs(sig["line"])]
        kinds, audio, bad, k = [], [], 0, 0
        while k < len(r) - 60:
            kind = self.START.get(tuple(r[k:k + 4]))
            if kind is None:
                k += 1
                bad += bool(kinds)
                continue
            k, bits = k + 4, []
            while len(bits) < 28 and k < len(r) - 1:
                one = r[k] == 1
                bits.append(int(one))
                k += 1 + one
            kinds.append(kind)
            audio.append(sum(b << i for i, b in enumerate(bits[8:24])))
            bad += sum(bits) & 1
        n = len(audio)
        first = next((i for i in range(0, 96, 1) if audio[:96] == (want + want)[i:i + 96]), None)
        ok = n >= 200 and not bad and first is not None and audio == [want[(first + i) % 96] for i in range(n)]
        return ok, f"{n} samples in order, {kinds.count('B')} block start(s), parity or framing errors {bad}"
