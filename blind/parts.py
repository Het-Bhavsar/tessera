# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""The outside ends of the wires, written from each protocol's description: an AC'97 codec, a 93C46
EEPROM, a Commodore serial-bus listener, an HDMI-CEC follower and a USB-C charger. They share nothing with
the firmware."""
import zlib

from rtl import Part

CLK = 60_000_000


def us(t):
    return round(t * CLK / 1e6)


class Codec(Part):
    """AC'97 codec: makes BIT_CLK (12.288 MHz, not a whole number of our clocks), samples on its falling
    edge, answers on its rising edge. Registers can be written and read back."""

    def __init__(self, sync, sdo, clk, sdi, hz=12_288_000):
        super().__init__()
        self.sync, self.sdo, self.clk, self.sdi = sync, sdo, clk, sdi
        self.half, self.t, self.n = CLK / hz / 2, 0.0, 0
        self.wake = 1
        self.drive = {clk: 0, sdi: 0}
        self.regs, self.pos, self.was_sync = {}, None, 0
        self.bits, self.out, self.answer = [], [0] * 256, None
        self.moved = 0                       # when SYNC or SDATA_OUT last changed
        self.setup, self.hold = 99.0, 99.0       # smallest seen, in clocks
        self.sampled = None
        self.audio = []

    def change(self, now, lv, old):
        if (lv ^ old) >> self.sync & 1 or (lv ^ old) >> self.sdo & 1:
            self.moved = now
            if self.sampled is not None and self.pos is not None:
                self.hold = min(self.hold, now - self.sampled)
        if self.wake is not None:
            return
        self.n += 1
        self.t += self.half
        self.wake = max(now + 1, round(self.t + self.half))
        level = self.n & 1
        self.drive[self.clk] = level
        if level:                                            # rising: next SDATA_IN bit
            self.drive[self.sdi] = self.out[self.pos] if self.pos is not None and self.pos < 256 else 0
            return
        if self.pos is not None:
            self.setup = min(self.setup, now - self.moved)
        self.sampled = now
        sync, bit = lv >> self.sync & 1, lv >> self.sdo & 1
        if self.pos is not None and self.pos < 256:
            self.bits.append(bit)
            self.pos += 1
            if self.pos == 256:
                self.frame()
        if sync and not self.was_sync:                       # slot 0 starts with the next bit
            self.pos, self.bits = 0, []
            self.out = self.reply()
        self.was_sync = sync

    def frame(self):
        num = lambda a, n: int("".join(map(str, self.bits[a:a + n])), 2)     # noqa: E731
        slot = lambda s: num(16 + 20 * (s - 1), 20)                          # noqa: E731
        tag = num(0, 16)
        if not tag >> 15:
            return
        if tag >> 14 & 1:
            reg = slot(1) >> 12 & 0x7F
            if slot(1) >> 19:
                self.answer = reg
            elif tag >> 13 & 1:
                self.regs[reg] = slot(2) >> 4
        if tag >> 12 & 1:
            self.audio.append((slot(3), slot(4)))

    def reply(self):
        tag, words = 0x8000, [0] * 12
        if self.answer is not None:
            tag |= 0x6000
            words[0], words[1] = self.answer << 12, self.regs.get(self.answer, 0) << 4
            self.answer = None
        return [tag >> i & 1 for i in range(15, -1, -1)] + [w >> i & 1 for w in words for i in range(19, -1, -1)]


class Eeprom93c46(Part):
    """93C46 in 16-bit mode: start bit, two opcode bits, six address bits. Busy after a write."""

    def __init__(self, cs, sk, si, so, busy_us=200):
        super().__init__()
        self.cs, self.sk, self.si, self.so, self.busy = cs, sk, si, so, us(busy_us)
        self.mem, self.enabled, self.free_at = [0xFFFF] * 64, False, 0
        self.bits, self.out, self.pending = None, [], None

    def change(self, now, lv, old):
        up = lv & ~old
        cs = lv >> self.cs & 1
        if up >> self.cs & 1:
            self.bits, self.out = [], []
            self.drive[self.so] = int(now >= self.free_at)           # status until a start bit
            self.wake = self.free_at if now < self.free_at else None
        elif cs and self.wake is None and self.bits == [] and now >= self.free_at:
            self.drive[self.so] = 1
        if (old & ~lv) >> self.cs & 1:
            self.drive[self.so] = None
            if self.pending and self.enabled:
                a, v = self.pending
                self.mem[a], self.free_at = v, now + self.busy
            self.pending = None
        if cs and up >> self.sk & 1:
            if self.out:
                self.drive[self.so] = self.out.pop(0)
                return
            bit = lv >> self.si & 1
            if self.bits or bit:
                self.bits.append(bit)
            if len(self.bits) == 1:
                self.drive[self.so] = None
            n = int("".join(map(str, self.bits)) or "0", 2)
            if len(self.bits) == 9:
                op, a = n >> 6 & 3, n & 63
                if op == 2:                                      # read: a 0 first, then the word
                    self.drive[self.so] = 0
                    self.out = [self.mem[a] >> i & 1 for i in range(15, -1, -1)]
                elif op == 0 and a >> 4 in (0, 3):
                    self.enabled = a >> 4 == 3
            if len(self.bits) == 25 and n >> 22 & 3 == 1:
                self.pending = (n >> 16 & 63, n & 0xFFFF)


class IecListener(Part):
    """A drive on the Commodore serial bus: takes commands under ATN and data when addressed."""

    def __init__(self, atn, clk, data, device):
        super().__init__()
        self.atn, self.clk, self.data, self.device = atn, clk, data, device
        self.state, self.active, self.log = "off", False, []
        self.bits, self.eoi, self.t = [], False, 0

    def after(self, now, t_us, state):
        self.wake, self.state = now + us(t_us), state

    def change(self, now, lv, old):
        clk, atn = lv >> self.clk & 1, lv >> self.atn & 1
        clk_up, clk_down = clk and not old >> self.clk & 1, not clk and old >> self.clk & 1
        due = self.wake is None
        if not atn and old >> self.atn & 1:                          # ATN: everybody listens
            self.drive[self.data] = None
            self.after(now, 300, "attend")
        elif atn and not old >> self.atn & 1 and not self.active:
            self.drive[self.data] = None
            self.wake, self.state = None, "off"
        elif self.state == "attend" and due:
            self.drive[self.data] = 0
            self.state = "hold"
            if clk:
                self.after(now, 80, "ready")
        elif self.state == "hold" and clk_up:
            self.after(now, 80, "ready")
        elif self.state == "ready" and due:                          # ready for data
            self.drive[self.data] = None
            self.bits, self.eoi = [], False
            self.after(now, 200, "wait")
        elif self.state == "wait" and clk_down:
            self.wake, self.state = None, "bits"
        elif self.state == "wait" and due:                           # 200 us of silence: last byte
            self.eoi = True
            self.drive[self.data] = 0
            self.after(now, 60, "eoi")
        elif self.state == "eoi" and due:
            self.drive[self.data] = None
            self.state = "after eoi"
        elif self.state == "after eoi" and clk_down:
            self.state = "bits"
        elif self.state == "bits" and clk_up:
            self.bits.append(lv >> self.data & 1)
        elif self.state == "bits" and clk_down and len(self.bits) == 8:
            self.after(now, 50, "accept")
        elif self.state == "accept" and due:
            self.drive[self.data] = 0
            byte = sum(b << i for i, b in enumerate(self.bits))
            self.log.append(("command" if not atn else "data", byte, self.eoi))
            if not atn and byte & 0xE0 == 0x20:
                self.active = byte & 31 == self.device
            self.state = "hold"
            if clk:
                self.after(now, 80, "ready")


class CecFollower(Part):
    """A device on the CEC line: decodes every message and acknowledges those sent to it."""

    def __init__(self, pin, address):
        super().__init__()
        self.pin, self.address = pin, address
        self.fell, self.rose, self.bits, self.bytes, self.messages, self.errors = None, None, None, [], [], []

    def change(self, now, lv, old):
        level, was = lv >> self.pin & 1, old >> self.pin & 1
        ms = lambda t: t / CLK * 1000                                # noqa: E731
        if self.wake is None and self.drive.get(self.pin) == 0:
            self.drive[self.pin] = None                              # end of our acknowledge
            return
        if was and not level:                                        # a bit starts
            if self.bits is not None and self.fell is not None and len(self.bits) < 10:
                total = ms(now - self.fell)
                if not (2.05 <= total <= 2.75 or 4.3 <= total <= 4.7):
                    self.errors.append(f"bit of {total:.2f} ms")
            self.fell = now
            if self.bits is not None and len(self.bits) == 9 and self.mine():
                self.drive[self.pin] = 0
                self.wake = now + us(1500)
                self.bits.append(0)
        elif level and not was and self.fell is not None:
            low = ms(now - self.fell)
            if 3.5 <= low <= 3.9:
                self.bits, self.bytes = [], []
            elif self.bits is not None and len(self.bits) < 10:
                if not (0.4 <= low <= 0.8 or 1.3 <= low <= 1.7):
                    self.errors.append(f"low for {low:.2f} ms")
                    self.bits = None
                    return
                self.bits.append(int(low < 1))
            if self.bits is not None and len(self.bits) == 10:
                self.bytes.append(int("".join(map(str, self.bits[:8])), 2))
                if self.bits[8]:
                    self.messages.append(bytes(self.bytes))
                    self.bits = None
                else:
                    self.bits = []

    def mine(self):
        head = self.bytes[0] if self.bytes else int("".join(map(str, self.bits[:8])), 2)
        return head & 15 == self.address


class Charger(Part):
    """A USB-C charger on the CC wire (USB Power Delivery source, revision 2). Offers `pdos`, takes a
    request, answers Accept and PS_RDY. Its bit rate can be off (`rate`), it can leave the first `mute`
    messages without a GoodCRC, damage the first `damage` messages it sends, and cut the first `cut` short.
    `log`: every good message it read; `ack_us`: how long it waited for each GoodCRC."""

    SYMBOL = (0b11110, 0b01001, 0b10100, 0b10101, 0b01010, 0b01011, 0b01110, 0b01111,
              0b10010, 0b10011, 0b10110, 0b10111, 0b11010, 0b11011, 0b11100, 0b11101)
    SOP, EOP = (0b11000, 0b11000, 0b11000, 0b10001), 0b01101

    def __init__(self, cc, pdos, rate=1.0, mute=0, damage=0, cut=0, lead=64):
        super().__init__()
        self.cc, self.pdos, self.unit, self.lead = cc, pdos, CLK / 600_000 / rate, lead
        self.mute, self.damage, self.cut = mute, damage, cut
        self.edges, self.timers, self.plan = [], [], []
        self.log, self.ack_us, self.sent, self.given_up = [], [], 0, []
        self.ident, self.waiting, self.left, self.sent_at, self.last = 0, None, 0, 0, None

    # ---- timers ----
    def at(self, t, what):
        self.timers.append((round(t), what))
        self.wake = min(x[0] for x in self.timers)

    def change(self, now, lv, old):
        if (lv ^ old) >> self.cc & 1 and not self.plan:
            self.edges.append(now)
            self.timers = [x for x in self.timers if x[1] != "end"]
            self.at(now + 3.5 * self.unit, "end")
        due = [x for x in self.timers if x[0] <= now]
        self.timers = [x for x in self.timers if x[0] > now]
        for _, what in due:
            if what == "end":
                self.read(now)
            elif what == "level":
                self.step(now)
            elif what == "timeout" and self.waiting is not None:
                self.again(now)
            elif isinstance(what, tuple):
                self.message(now, *what)
        self.wake = min((x[0] for x in self.timers), default=None)

    # ---- sending ----
    def offer(self, now):
        self.message(now, 1, self.pdos)

    def message(self, now, kind, objects=()):
        header = kind | 1 << 5 | 1 << 6 | 1 << 8 | self.ident << 9 | len(objects) << 12
        self.waiting, self.left = (header, tuple(objects)), 4
        self.again(now)

    def again(self, now):
        if not self.left:
            self.given_up.append(self.waiting)
            self.waiting = None
            return
        self.left -= 1
        self.transmit(now, *self.waiting)

    def transmit(self, now, header, objects=()):
        body = header.to_bytes(2, "little") + b"".join(o.to_bytes(4, "little") for o in objects)
        body += zlib.crc32(body).to_bytes(4, "little")
        symbols = list(self.SOP)
        if self.damage:                                          # a wrong but valid symbol: only the CRC can tell
            self.damage -= 1
            body = body[:-5] + bytes([body[-5] ^ 0x10]) + body[-4:]
        for b in body:
            symbols += [self.SYMBOL[b & 15], self.SYMBOL[b >> 4]]
        symbols.append(self.EOP)
        bits = [k & 1 for k in range(self.lead)] + [s >> i & 1 for s in symbols for i in range(5)]
        self.sent += 1
        if self.cut:
            self.cut -= 1
            bits = bits[:self.lead + 20 + 25]
        level, t, plan = 0, float(now + 60), [(now + 1, 0)]
        for b in bits:
            level ^= 1
            plan.append((t, level))
            if b:
                level ^= 1
                plan.append((t + self.unit, level))
            t += 2 * self.unit
        level ^= 1
        plan.append((t, level))
        plan += [(t + 2 * self.unit, 0)] if level else []
        plan.append((t + 3 * self.unit, None))
        self.plan = plan
        self.timers = [x for x in self.timers if x[1] != "level"]     # a newer message replaces an older one
        self.at(plan[0][0], "level")

    def step(self, now):
        t, level = self.plan.pop(0)
        self.drive[self.cc] = level
        if self.plan:
            self.at(max(now + 1, self.plan[0][0]), "level")
        else:
            self.edges, self.sent_at = [], now
            if self.waiting is not None:
                self.at(now + us(1000), "timeout")

    # ---- receiving ----
    def read(self, now):
        e, self.edges = self.edges, []
        gaps = [(b - a) / (CLK / 600_000) for a, b in zip(e, e[1:])]
        for start in range(min(6, len(gaps))):
            got = self.decode(gaps[start:])
            if got:
                return self.good(now, got, (e[0] - self.sent_at) / CLK * 1e6)

    def decode(self, gaps):
        bits, k = "", 0
        while k < len(gaps):
            if 1.7 < gaps[k] < 2.3:
                bits, k = bits + "0", k + 1
            elif k + 1 < len(gaps) and 0.7 < gaps[k] < 1.3 and 0.7 < gaps[k + 1] < 1.3:
                bits, k = bits + "1", k + 2
            else:
                break
        flat = "".join(str(s >> i & 1) for s in self.SOP for i in range(5))
        k = bits.find(flat)
        if k < 0:
            return None
        nibbles, k = [], k + 20
        while k + 5 <= len(bits):
            s = sum(int(c) << i for i, c in enumerate(bits[k:k + 5]))
            k += 5
            if s == self.EOP:
                body = bytes(a | b << 4 for a, b in zip(nibbles[::2], nibbles[1::2]))
                ok = len(body) >= 6 and zlib.crc32(body[:-4]) == int.from_bytes(body[-4:], "little")
                return body[:-4] if ok else None
            if s not in self.SYMBOL:
                return None
            nibbles.append(self.SYMBOL.index(s))
        return None

    def good(self, now, body, wait_us):
        header = int.from_bytes(body[:2], "little")
        objects = [int.from_bytes(body[k:k + 4], "little") for k in range(2, len(body), 4)]
        kind, ident, count = header & 31, header >> 9 & 7, header >> 12 & 7
        self.log.append((header, objects))
        if kind == 1 and count == 0:                             # GoodCRC
            if self.waiting is not None and ident == self.ident:
                self.ack_us.append(wait_us)
                done, self.waiting = self.waiting[0] & 31, None
                self.ident = self.ident + 1 & 7
                if done == 3:                                    # Accept was heard: power is ready soon
                    self.at(now + us(500), (6, ()))
            return
        if self.mute:
            self.mute -= 1
            return
        self.transmit(now + us(30), 1 | 1 << 5 | 1 << 6 | 1 << 8 | ident << 9)
        if kind == 2 and count == 1 and ident != self.last:
            self.last = ident
            self.at(now + us(1500), (3, ()))
