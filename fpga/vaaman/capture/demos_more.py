# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""More demos for the logic analyzer (22 Dec 2026): the line codes of the Line Code Atlas, the
protocols added on 21 Dec (MIDI, LIN, Modbus RTU, I2S, MDIO, Wiegand) and the "what code is
this?" loop. Same rules as demos.py: the capture is checked by a device model or a waveform
written from the protocol's own definition, never by Tessera's tables or programs.

On the chip model every demo here passes at 48 and 60 MHz (CI). On the Vaaman board none of
them has run yet: see the README in this folder for what each one needs.
"""

import os
import sys

from tessera.decode import uart_decode
from tessera.devices import (I2sReceiver, LinSlave, MdioPhy, ModbusSlave, WiegandController)
from tessera.identify import identify
from tessera.protocols import (EdgeCapture, I2sTx, LineRx, LineTx, LinMaster, Mdio, MidiOut,
                               Modbus, WiegandTx, midi_messages, wiegand26)
from tessera.regs import LINE_CODES, ui, uio, uo

from demos import chips, demo, replay

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "atlas"))
from classify import NAMED, find_table, wave  # noqa: E402  (codes written out as waveforms)


def replay_nets(device, sig):
    """Feed several captured lines through a device model, one sample per chip clock."""
    names = list(sig)
    for now in range(min(len(sig[n]) for n in names)):
        device.clock({n: sig[n][now] for n in names}, now)
    return device


def found(got, want):
    """Index of `want` in `got`; the first chip may sit on the idle level (no edge to find it by)."""
    for k in range(len(got) - len(want) + 2):
        if got[k:k + len(want)] == want or (k and [want[0]] + got[k:k + len(want) - 1] == want):
            return k
    if [want[0]] + got[:len(want) - 1] == want:
        return 0
    return -1


# ---------------------------------------------------------------- line codes from the atlas

def _line_code(short, name, table=None, k=None, toggle=None):
    if table is None:                                   # a textbook code: search for its table
        _, k, ref, _ = next(n for n in NAMED if n[0] == name)
        toggle, table = find_table(k, ref)[0]
    else:
        ref = lambda bits, lvl: wave(bits, table, k, toggle, lvl)

    @demo(f"line_{short}", {"line": uo(3)}, 0.001)
    class Line:
        __doc__ = f"{name}: table 0x{table:04x}, {k} chips per bit, sent by the line coder."
        words = [0xC0FFEE11, 0x5AA5F00F]
        chip = 8        # clocks. With 6, a 24 MS/s analyzer sometimes reads a 3-chip run as 4

        def prepare(self, dev, ctx):
            self.tx = LineTx(dev, 0, uo(3), code=(table, k, toggle), chip_clocks=self.chip)

        def go(self, dev, ctx):
            self.tx.send(self.words)
            return ref([(w >> i) & 1 for w in self.words for i in range(32)], 0)

        def check(self, sig, ctx, want):
            got = chips(sig["line"], self.chip)
            # the last run of the frame has no closing edge: compare up to the last edge
            while want and want[-1] == want[-2]:
                want = want[:-1]
            idx = found(got, want[:-1])
            return idx >= 0, (f"{name}, table 0x{table:04x}: {len(want) - 1} chips as the definition "
                              f"gives them, found at chip {idx} of {len(got)}")
    return Line


_line_code("fm0", "Biphase-space (FM0)")
_line_code("miller", "Miller (delay code, MFM)")
_line_code("biphase_mark", "Biphase-mark (FM, FM1)")
_line_code("diff_manchester", "Differential Manchester")
_line_code("pwm_quarter", "Pulse width 1/4 and 3/4")
_line_code("no_name_1537", "a coding with no textbook name", table=0x1537, k=3, toggle=1)


# ---------------------------------------------------------------- protocols of 21 Dec

@demo("midi", {"tx": uo(1)}, 0.0025)
class Midi:
    data = bytes([0x90, 60, 100, 64, 90])               # two notes, the second on running status

    def prepare(self, dev, ctx):
        self.out = MidiOut(dev, 0, uo(1))

    def go(self, dev, ctx):
        self.out.write(self.data)
        return [(0x90, 60, 100), (0x90, 64, 90)]

    def check(self, sig, ctx, want):
        got = midi_messages(bytes(uart_decode(sig["tx"], self.out.bit)[0]))
        return got == want, f"messages {got} at 31,250 baud ({self.out.bit} clocks per bit)"


@demo("lin_frame", {"lin": uo(1)}, 0.0045,
      needs="optional: a LIN transceiver (TXD = uo[1]); the analyzer on TXD is enough")
class Lin:
    ident, data = 0x22, b"\xa5\x5a"

    def prepare(self, dev, ctx):
        self.bit = dev.clocks(19200)
        self.lin = LinMaster(dev, 0, 1, uo(1), ui(3), baud=19200)

    def go(self, dev, ctx):
        for w in LinMaster.words(self.ident, self.data):
            dev.push(0, w)
        return (self.ident, self.data, True)

    def check(self, sig, ctx, want):
        node = replay(LinSlave("lin", self.bit, subscribe={self.ident: len(self.data)}), "lin", sig["lin"])
        brk = node.breaks[0][1] / self.bit if node.breaks else 0
        ok = node.frames == [want] and not node.errors and brk >= 12.9
        return ok, (f"slave model: frames {node.frames}, break {brk:.2f} bit times, "
                    f"errors {node.errors[:3]}")


@demo("modbus_request", {"tx": uo(1)}, 0.0016,
      needs="optional: an RS-485 transceiver (DI = uo[1]); the analyzer on DI is enough")
class ModbusRequest:
    req = bytes([0x11, 3, 0, 0x6B, 0, 3])               # read 3 holding registers from unit 0x11

    def prepare(self, dev, ctx):
        self.bit = dev.clocks(115200)
        self.mb = Modbus(dev, 0, 1, uo(1), ui(3), baud=115200)

    def go(self, dev, ctx):
        dev.push_all(0, Modbus.words(self.req))         # 3.5 characters of silence would end the frame
        return self.req

    def check(self, sig, ctx, want):
        unit = replay(ModbusSlave("tx", "unused", self.bit, addr=0x11), "tx", sig["tx"] + [1] * (45 * self.bit))
        ok = unit.requests == [want] and unit.bad_crc == 0 and not unit.errors
        return ok, (f"server model: requests {[r.hex() for r in unit.requests]}, frames with a "
                    f"wrong CRC {unit.bad_crc} (the CRC bytes come from the chip's CRC unit)")


@demo("i2s", {"sd": uo(1), "bclk": uo(2), "ws": uo(3)}, 0.0005)
class I2s:
    frames = [(0x80000001, 0x7FFFFFFE), (0x12345678, 0x9ABCDEF0), (0xDEADBEEF, 0x00C0FFEE)]

    def prepare(self, dev, ctx):
        self.i2s = I2sTx(dev, 2, uo(1), uo(2), half=16)

    def go(self, dev, ctx):
        self.i2s.write([(0, 0)] + self.frames + [(0, 0)])   # a frame of silence first and last
        return self.frames

    def check(self, sig, ctx, want):
        dac = replay_nets(I2sReceiver("bclk", "ws", "sd"), sig)
        n = len(want)
        ok = (dac.left[:n] == [f[0] for f in want] and dac.right[1:n + 1] == [f[1] for f in want]
              and not dac.errors)
        return ok, (f"DAC model: left {[hex(v) for v in dac.left[:n]]}, right "
                    f"{[hex(v) for v in dac.right[1:n + 1]]}, {self.i2s.sample_rate:,.0f} frames per second")


@demo("mdio_write", {"mdc": uo(1), "mdio": uio(0)}, 0.0005,
      needs="a 4.7 kOhm pull-up to 3.3 V on uio[0] (the same one I2C needs); optional: an Ethernet PHY")
class MdioWrite:
    def prepare(self, dev, ctx):
        if ctx.model:
            ctx.bench.net("mdio", uio(0))
            ctx.bench.net("mdc", uo(1), push_pull=True)
            ctx.bench.add(MdioPhy("mdc", "mdio", addr=5, regs={2: 0x0022}))
        self.m = Mdio(dev, 2, uo(1), uio(0))

    def go(self, dev, ctx):
        self.m.write(5, 0, 0x1200)
        self.id = self.m.read(5, 2)                     # None unless a PHY answers at address 5
        return ("w", 0, 0x1200)

    def check(self, sig, ctx, want):
        phy = replay_nets(MdioPhy("mdc", "mdio", addr=5), sig)
        ok = want in phy.log
        return ok, (f"PHY model on the capture: {phy.log[:2]}; read of register 2 returned "
                    f"{'nothing (no PHY)' if self.id is None else hex(self.id)}")


@demo("wiegand", {"d0": uo(4), "d1": uo(5)}, 0.030,
      needs="optional: a door controller's D0/D1 inputs through a 5 V level shifter")
class Wiegand:
    def prepare(self, dev, ctx):
        self.scale = 20 if ctx.model else 1
        self.seconds = 0.030 / self.scale
        self.w = WiegandTx(dev, 1, uo(4), scale=self.scale)

    def go(self, dev, ctx):
        self.w.send(wiegand26(0x5A, 0xC33C))
        return (0x5A, 0xC33C, True)

    def check(self, sig, ctx, want):
        ctl = replay_nets(WiegandController("d0", "d1", clock_hz=ctx.clock_hz, scale=self.scale), sig)
        ok = ctl.code26() == want and len(ctl.bits) == 26 and not ctl.errors
        return ok, (f"controller model: facility, card, parity ok = {ctl.code26()}, "
                    f"{len(ctl.bits)} pulses, errors {ctl.errors[:3]}")


# ---------------------------------------------------------------- what code is this?

@demo("identify_fm0", {"line": uo(1)}, 0.005,
      needs="a jumper from uo[1] (pin 5) to ui[3] (pin 29), or to the ui[N] of --jumper-in")
class IdentifyFm0:
    """Engine 1 sends a frame in FM0. Engine 0 stamps every edge it sees on ui[3]; the SDK works
    out the chip time and the table from those times and a known 8-bit start. Engine 0 is then
    reloaded as a receiver with the table that was found and reads a second frame. The check also
    runs the identifier on the analyzer's own capture: both must name the same table."""
    pre = [1, 0, 1, 1, 0, 0, 1, 0]
    second = [0x600DF00D, 0x12345678]

    def prepare(self, dev, ctx):
        # ui[3] is header pin 29, which the CP2102's TXD also wants: --jumper-in picks another
        # input (5, 6, 7 = pins 11, 12, 14) so both can stay wired. The test is the same either way.
        self.inp = ui(getattr(ctx, "jumper_in", 3))
        if ctx.model:
            ctx.bench.net("jumper", [uo(1), self.inp], push_pull=True)
        # one host round trip per edge: fast on the model, about a millisecond over USB
        self.chip = 400 if ctx.model else 60000
        self.quiet = 30 if ctx.model else 20000
        self.seconds = 2.2 * 130 * self.chip / ctx.clock_hz
        bits = self.pre + [(0x9E3779B97F4A7C15 >> i) & 1 for i in range(56)]
        self.bits = bits
        self.words = [sum(b << i for i, b in enumerate(bits[w * 32:w * 32 + 32])) for w in range(2)]
        self.cap = EdgeCapture(dev, 0, self.inp, idle=0)
        self.tx = LineTx(dev, 1, uo(1), code=LINE_CODES["fm0"], chip_clocks=self.chip)

    def go(self, dev, ctx):
        self.tx.send(self.words)
        edges = self.cap.read(quiet=self.quiet)
        res = identify(edges, 1, known=self.pre)
        self.best = res[0] if res else None
        self.got = None
        if self.best:
            b = self.best
            rx = LineRx(dev, 0, self.inp, code=(b["table"], b["k"], b["toggle"]),
                        chip_clocks=round(b["period"]), align=b["align"], eof_n=6)
            self.tx.send(self.second)
            # not rx.receive: its 300 polls last a few ms over USB, and this frame takes 128 ms
            self.got = dev.drain(rx.eng, 2, tries=100_000)
        return LINE_CODES["fm0"]

    def check(self, sig, ctx, want):
        if not self.best:
            return False, "the edge times the chip stamped fit no table"
        b = self.best
        chip_side = (b["table"], b["k"], b["toggle"]) == want and b["bits"] == self.bits[:len(b["bits"])]
        s = sig["line"]
        edges = [i for i in range(1, len(s)) if s[i] != s[i - 1]]
        frame1 = [e for e in edges if e - edges[0] < 131 * self.chip]      # the first frame only
        la = identify(frame1, 1, known=self.pre)
        la_side = bool(la) and (la[0]["table"], la[0]["k"], la[0]["toggle"]) == want
        ok = chip_side and la_side and self.got == self.second
        return ok, (f"chip's edge stamps: {b['name']} (table 0x{b['table']:04x}), {b['period']:.1f} "
                    f"clocks per chip, {len(b['bits'])} bits read; analyzer capture: "
                    f"{la[0]['name'] if la else 'no table'}; second frame received with the found "
                    f"table: {self.got == self.second}")
