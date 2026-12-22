# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Units for the twin hunter: two SPI memories and a UART device, each good and with one rule broken.
What a unit does (Ram, Fram, Meter) is kept apart from its wires (SpiUnit, UartUnit), so test_twin.py can
play a sequence on the plain Python object as the outside judge."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "blind"))
from rtl import Part  # noqa: E402


# ---------------- serial RAM (23K256 style): write 02, read 03, 16-bit address ----------------
class Ram:
    fill = 0xFF

    def __init__(self):
        self.mem, self.n, self.cmd, self.addr = {}, 0, 0, 0

    def select(self):
        self.n = 0

    def byte(self, b):
        """One byte in; returns the byte that goes out during the next one."""
        self.n += 1
        if self.n == 1:
            self.cmd = b
            return self.command(b)
        if self.cmd not in (2, 3):
            return 0
        if self.n <= 3:
            self.addr = (self.addr << 8 | b) & 0xFFFF
            return self.get(self.addr) if self.cmd == 3 and self.n == 3 else 0
        if self.cmd == 2:
            self.put(self.addr, b)
        self.addr = self.next(self.addr)
        return self.get(self.addr) if self.cmd == 3 else 0

    def command(self, b):
        return 0

    def deselect(self):
        pass

    def next(self, a):
        return a + 1 & 0xFFFF

    def put(self, a, v):
        self.mem[a] = v

    def get(self, a):
        return self.mem.get(a, self.fill)

    def answer(self, sent, nread):
        """The same transaction without wires."""
        self.select()
        for b in sent:
            out = self.byte(b)
        got = 0
        for k in range(nread):
            got = got << 8 | out
            out = self.byte(0) if k < nread - 1 else 0
        self.deselect()
        return got


class RamWrapsAt8(Ram):
    """A read that goes on past the end of an 8-byte block starts again in the same block."""

    def next(self, a):
        return a & ~7 | (a + 1 & 7) if self.cmd == 3 else super().next(a)


class RamAddressShort(Ram):
    """Writing address 11 also writes address 3: an address line is weak when bit 3 and bits 1:0 are high."""

    def put(self, a, v):
        super().put(a, v)
        if a & 15 == 11:
            super().put(a & ~8, v)


class RamLosesThird(Ram):
    """The third write in a row, with no read in between, is lost."""
    row = 0

    def deselect(self):
        self.row = self.row + 1 if self.cmd == 2 else 0

    def put(self, a, v):
        if self.row % 3 != 2:
            super().put(a, v)


class RamPattern(Ram):
    """A byte that equals the one written before it, turned upside down, is stored with bit 0 wrong."""
    before = 0

    def put(self, a, v):
        super().put(a, v ^ 1 if v ^ self.before == 0xFF else v)
        self.before = v


# ---------------- FRAM (MB85RS64 style): the RAM's commands, writes only after 06 ----------------
class Fram(Ram):
    """Write enable (06) opens the memory for one write; 04 closes it; 05 reads the status register."""
    wel = wrote = False

    def command(self, b):
        self.wrote = False
        if b == 6:
            self.wel = True
        elif b == 4:
            self.wel = False
        return self.status() if b == 5 else 0

    def status(self):
        return 2 * self.wel

    def put(self, a, v):
        if self.wel:
            super().put(a, v)
            self.wrote = True

    def deselect(self):
        if self.wrote:
            self.wel = False


class FramIgnoresDisable(Fram):
    """04 does not close the memory."""

    def command(self, b):
        was = self.wel
        out = super().command(b)
        if b == 4:
            self.wel = was
        return out


class FramStaysOpen(Fram):
    """The memory stays open after a write."""

    def deselect(self):
        pass


class FramOpensOnStatus(Fram):
    """Reading the status register twice in a row opens the memory."""
    twice = 0

    def command(self, b):
        self.twice = self.twice + 1 if b == 5 else 0
        out = super().command(b)
        if self.twice == 2:
            self.wel = True
        return out


# ---------------- a UART device: "W" a d -> "K", "R" a -> d, "S" -> two status bytes, else "E" ----------
class Meter:
    def __init__(self):
        self.reg, self.count, self.last = [0] * 16, 0, 0

    def answer(self, sent, nread=None):
        c = sent[:1]
        if c == b"W" and len(sent) == 3:
            self.write(sent[1] & 15, sent[2])
            out = b"K"
        elif c == b"R" and len(sent) == 2:
            out = bytes([self.read(sent[1] & 15)])
        elif sent == b"S":
            out = self.state()
        else:
            out = self.wrong()
        self.last = c
        return out

    def write(self, a, d):
        self.reg[a] = d
        self.count = self.count + 1 & 255

    def read(self, a):
        return self.reg[a]

    def state(self):
        return bytes([self.count, self.reg[0]])

    def wrong(self):
        return b"E"


class MeterDeafAfterError(Meter):
    """After a command it does not know, the next write is acknowledged but not done."""

    def write(self, a, d):
        if self.last not in (b"W", b"R", b"S", 0):
            return
        super().write(a, d)


class MeterEatsReturn(Meter):
    """A register that holds 0x0D (carriage return) is not sent."""

    def answer(self, sent, nread=None):
        return super().answer(sent).replace(b"\r", b"")


class MeterMixesUp(Meter):
    """Reading register 5 right after writing register 4 returns register 4."""
    just = None

    def write(self, a, d):
        super().write(a, d)
        self.just = a

    def read(self, a):
        return self.reg[4] if a == 5 and self.just == 4 and self.last == b"W" else self.reg[a]


class MeterTalksTwice(Meter):
    """The status is sent twice when nothing was written since the last status."""
    seen = -1

    def state(self):
        out = super().state()
        again, self.seen = self.seen == self.count, self.count
        return out * 2 if again else out


GOOD = (Ram, Fram, Meter)
BAD_RAMS = (RamWrapsAt8, RamAddressShort, RamLosesThird, RamPattern)
BAD_FRAMS = (FramIgnoresDisable, FramStaysOpen, FramOpensOnStatus)
BAD_METERS = (MeterDeafAfterError, MeterEatsReturn, MeterMixesUp, MeterTalksTwice)


# ---------------- wires ----------------
class SpiUnit(Part):
    """SPI mode 0 around a memory: samples on the rising edge, changes its output on the falling edge.
    `power`: a pin that, when high, takes its supply away."""

    def __init__(self, unit, cs, sck, si, so, power=None):
        super().__init__()
        self.unit, self.cs, self.sck, self.si, self.so, self.power = unit, cs, sck, si, so, power
        self.n, self.inb, self.out, self.steps = 0, 0, 0, 0

    def change(self, now, lv, old):
        diff = lv ^ old
        if self.power is not None and lv >> self.power & 1:
            self.unit = type(self.unit)()
        elif diff >> self.cs & 1:
            if lv >> self.cs & 1:
                self.unit.deselect()
                self.drive[self.so] = None
            else:
                self.unit.select()
                self.n = self.inb = self.out = 0
                self.steps += 1
                self.drive[self.so] = 0
        elif diff >> self.sck & 1 and not lv >> self.cs & 1:
            if lv >> self.sck & 1:
                self.inb = self.inb << 1 & 0xFF | lv >> self.si & 1
                self.n += 1
            else:
                if self.n == 8:
                    self.out, self.n = self.unit.byte(self.inb), 0
                self.drive[self.so] = self.out >> (7 - self.n) & 1


class UartUnit(Part):
    """UART around a Meter: a command ends after 12 quiet bit times, the answer starts `think` clocks later. A pulse on `reset` starts the device afresh."""

    def __init__(self, unit, rx, tx, reset, bit, think=500):
        super().__init__()
        self.unit, self.rx, self.tx, self.reset, self.bit, self.think = unit, rx, tx, reset, bit, think
        self.state, self.got, self.t, self.k, self.v, self.queue, self.steps = "idle", b"", 0, 0, 0, [], 0
        self.drive[tx] = 1

    def change(self, now, lv, old):
        fell = (old & ~lv) >> self.rx & 1
        if (lv & ~old) >> self.reset & 1:
            self.unit = type(self.unit)()
            self.state, self.got, self.queue, self.wake, self.drive[self.tx] = "idle", b"", [], None, 1
            return
        if self.state in ("idle", "gap") and fell:
            self.state, self.k, self.v = "rx", 0, 0
            self.wake = now + self.bit * 3 // 2
        elif self.wake is not None:
            return
        elif self.state == "rx":
            if self.k < 8:
                self.v |= (lv >> self.rx & 1) << self.k
                self.k += 1
                self.wake = now + self.bit
            else:
                self.got += bytes([self.v])
                self.state, self.wake = "gap", now + 12 * self.bit
        elif self.state == "gap":
            bits = [b for c in self.unit.answer(self.got) for b in [0] + [c >> i & 1 for i in range(8)] + [1]]
            self.steps += 1
            self.got, self.queue = b"", bits
            self.state, self.wake = ("tx", now + self.think) if bits else ("idle", None)
        elif self.state == "tx":
            if self.queue:
                self.drive[self.tx] = self.queue.pop(0)
                self.wake = now + self.bit
            else:
                self.state = "idle"


# ---------------- a wire with a line code of its own ----------------
# {(previous bit, bit): levels, one character per chip}. Written out by hand here, not taken from the SDK.
NO_NAME = {(0, 0): "1000", (0, 1): "1100", (1, 0): "1110", (1, 1): "1010"}       # depends on the bit before
MANCHESTER = {(0, 0): "10", (0, 1): "01", (1, 0): "10", (1, 1): "01"}
THREE = {(0, 0): "100", (0, 1): "110", (1, 0): "110", (1, 1): "100"}            # high longer = the bit changed


def line_levels(code, data):
    out, prev = "", 0
    for byte in data:
        for i in range(8):
            out += code[prev, byte >> i & 1]
            prev = byte >> i & 1
    return out


def line_bytes(code, levels):
    """Whole bytes read from chip levels; stops at the first pattern the code does not have."""
    k, prev, bits = len(code[0, 0]), 0, []
    for i in range(0, len(levels) - k + 1, k):
        bit = next((b for b in (0, 1) if code[prev, b] == levels[i:i + k]), None)
        if bit is None:
            break
        bits.append(bit)
        prev = bit
    return bytes(sum(b << j for j, b in enumerate(bits[i:i + 8])) for i in range(0, len(bits) - 7, 8))


class LineUnit(Part):
    """A device behind two wires that idle low. A frame is the sync byte and the command; the answer has the sync
    byte too. Anything that does not start with the sync byte is ignored. A pulse on `reset` starts it afresh."""

    def __init__(self, unit, rx, tx, reset, code, chip, sync, think=2000):
        super().__init__()
        self.unit, self.rx, self.tx, self.reset = unit, rx, tx, reset
        self.code, self.chip, self.sync, self.think = code, chip, sync, think
        self.edges, self.out, self.state, self.steps, self.drive[tx] = [], "", "idle", 0, 0

    def change(self, now, lv, old):
        if (lv & ~old) >> self.reset & 1:
            self.unit = type(self.unit)()
            self.edges, self.out, self.state, self.wake, self.drive[self.tx] = [], "", "idle", None, 0
        elif self.state in ("idle", "rx") and (lv ^ old) >> self.rx & 1:
            self.edges.append(now)
            self.state, self.wake = "rx", now + 7 * self.chip
        elif self.wake is None and self.state == "rx":                       # quiet: the frame is over
            levels = "".join("10"[i & 1] * round((b - a) / self.chip) for i, (a, b) in
                             enumerate(zip(self.edges, self.edges[1:] + [now])))
            start = line_levels(self.code, bytes([self.sync]))       # chips before the first edge look like a quiet wire
            levels = start[:len(start) - len(start.lstrip("0"))] + levels
            got, self.edges, self.state = line_bytes(self.code, levels), [], "idle"
            if got[:1] == bytes([self.sync]):
                self.steps += 1
                self.out = line_levels(self.code, bytes([self.sync]) + self.unit.answer(got[1:])) + "0"
                self.state, self.wake = "tx", now + self.think
        elif self.wake is None and self.state == "tx":
            self.drive[self.tx], self.out = int(self.out[0]), self.out[1:]
            if self.out:
                self.wake = now + self.chip
            else:
                self.state = "idle"


class Controller(Part):
    """The other end of a working system: sends its commands on `tx`, over and over, with a pause after each."""

    def __init__(self, commands, tx, code, chip, sync, pause):
        super().__init__()
        self.frames = [line_levels(code, bytes([sync]) + c) + "0" for c in commands]
        self.tx, self.chip, self.pause, self.k, self.out = tx, chip, pause, 0, ""
        self.drive[tx], self.wake = 0, pause

    def change(self, now, lv, old):
        if self.wake is not None:
            return
        if not self.out:
            self.out = self.frames[self.k % len(self.frames)]
            self.k += 1
        self.drive[self.tx], self.out = int(self.out[0]), self.out[1:]
        self.wake = now + (self.chip if self.out else self.pause)
