# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Drivers for the eight protocols that a public random draw picked on 22 Dec 2026 (blind/README.md)."""

from ..regs import LINE_CODES, crc_regs, lccfg, pincfg, rxcfg, shiftcfg, sidecfg
from . import Commands, Driver

TXEMPTY = 30


class SpdifTone(Driver):
    """S/PDIF source that repeats up to 64 stereo samples (16 bit) with no host. The rate is
    clk / (128 * chip): with chip = 10, 46.875 kHz at 60 MHz and exactly 48 kHz at 61.44 MHz."""

    program = "spdif/tone.tas"

    def __init__(self, dev, eng, pin, samples, chip=10, status=b""):
        super().__init__(dev, eng)
        samples = list(samples)
        if not 1 <= len(samples) <= 64:
            raise ValueError("1 to 64 stereo samples")
        dev.load(eng, self.program, N=len(samples))
        dev.load_data(eng, 104, bytes(status).ljust(24, b"\0"))
        dev.load_data(eng, 128, b"".join((a & 0xFFFF | (b & 0xFFFF) << 16).to_bytes(4, "little") for a, b in samples))
        dev.configure(eng, pin=pincfg(), shift=shiftcfg(out_right=1), mask=1 << pin, lcdiv=chip,
                      lc=lccfg((LINE_CODES["nrz"][0], 1, 1), pin), cpoly=1, cinit=0, ccfg=0, cxor=0)
        self._start()


class AudTrace(Driver):
    """Renesas AUD trace output: AUDATA0-3 and nAUDSYNC on five pins from `data`, AUDCK on `clk`."""

    def __init__(self, dev, eng, data, clk):
        super().__init__(dev, eng)
        dev.load(eng, "aud/trace.tas")
        dev.configure(eng, pin=pincfg(out_base=data, out_count=5, set_base=data, set_count=5, jmp_pin=TXEMPTY),
                      side=sidecfg(base=clk, bits=1), shift=shiftcfg(out_right=1), mask=31 << data | 1 << clk)
        self._start()

    def branch(self, address):
        self.dev.push(self.eng, address & 0xFFFFFFFF)


class MorseKeyer(Driver):
    """Morse code from text. `wpm`: words a minute (PARIS), 1200 ms / wpm per dot."""

    CODE = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", (
        ".- -... -.-. -.. . ..-. --. .... .. .--- -.- .-.. -- -. --- .--. --.- .-. ... - ..- ...- .-- -..- -.-- --.. "
        "----- .---- ..--- ...-- ....- ..... -.... --... ---.. ----.").split()))
    CODE.update({".": ".-.-.-", ",": "--..--", ":": "---...", "?": "..--..", "-": "-....-", "/": "-..-.",
                 "(": "-.--.", ")": "-.--.-", "=": "-...-", "+": ".-.-.", "@": ".--.-."})

    @classmethod
    def table(cls):
        out = bytearray(64)
        for ch, code in cls.CODE.items():
            out[ord(ch) - 32] = sum((e == "-") << i for i, e in enumerate(code)) | 1 << len(code)
        return bytes(out)

    def __init__(self, dev, eng, pin, wpm=20):
        super().__init__(dev, eng)
        words = dev.load(eng, "morse/keyer.tas", MS=max(1, round(1200 / wpm)), TICK=dev.clocks(1000))
        assert len(words) == 48                      # TABLE
        dev.load_data(eng, 48, self.table())
        dev.configure(eng, pin=pincfg(set_base=pin, set_count=1, jmp_pin=TXEMPTY), shift=shiftcfg(out_right=1),
                      mask=1 << pin)
        self._start()

    def send(self, text):
        for ch in text.upper():
            if ch != " " and ch not in self.CODE:
                raise ValueError(f"no Morse code for {ch!r}")
            self.dev.push(self.eng, ord(ch) - 32, tries=100_000)


class Ac97Controller:
    """AC'97 controller on three engines: one keeps SYNC and SDATA_OUT in step with the codec's
    BIT_CLK, one feeds it frames from memory (8 frames, repeated), one reads the codec's status slots."""

    def __init__(self, dev, sync, sdata_out, bit_clk, sdata_in):
        if sdata_out != sync + 1:
            raise ValueError("SDATA_OUT must be the pin after SYNC")
        self.dev = dev
        self.bits, self.ring, self.status = Driver(dev, 0), Driver(dev, 1), Driver(dev, 2)
        dev.load(0, "ac97/link.tas")
        dev.configure(0, pin=pincfg(out_base=sync, out_count=2, set_base=sync, set_count=2, in_base=bit_clk),
                      shift=shiftcfg(out_right=1, autopull=1, pull_th=32), mask=3 << sync)
        dev.load(1, "ac97/ring.tas")
        dev.load(2, "ac97/status.tas", SYNC=sync, CLK=bit_clk)
        dev.configure(2, pin=pincfg(in_base=sdata_in), shift=shiftcfg(in_right=0))

    @staticmethod
    def frame(slots, ready=1):
        """256 (sync, data) pairs. slots: {slot number 1-12: 20-bit value}."""
        bits = [ready] + [int(s in slots) for s in range(1, 13)] + [0, 0, 0]
        for s in range(1, 13):
            bits += [slots.get(s, 0) >> i & 1 for i in range(19, -1, -1)]
        # SYNC goes up one bit before slot 0 and down one bit before slot 1
        return [(int(k == 255 or k < 15), b) for k, b in enumerate(bits)]

    @staticmethod
    def write_register(reg, value):
        return {1: reg << 12, 2: value << 4}

    @staticmethod
    def read_register(reg):
        return {1: 1 << 19 | reg << 12}

    def play(self, frames):
        """frames: eight dicts of slots. They repeat until the next call."""
        if len(frames) != 8:
            raise ValueError("eight frames")
        pairs = [p for f in frames for p in self.frame(f)]
        words = [sum((s | d << 1) << 2 * i for i, (s, d) in enumerate(pairs[k:k + 16])) for k in range(0, 2048, 16)]
        self.dev.stop(3)
        self.dev.flush(3)
        self.dev.load_data(1, 128, b"".join(w.to_bytes(4, "little") for w in words))
        self.dev.link({1: 0})
        self.dev.start(self.dev.enabled | 7, 7)

    def read_status(self, tries=64):
        """The next status the codec sends: (register, value)."""
        a = 0
        for _ in range(2 * tries):
            w = self.dev.drain(2, 1)[0]
            if w >> 31:                              # first word of a frame: the ready bit leads it
                a = w
            elif a >> 29 == 7:                       # ready, slots 1 and 2 valid: 16 + 20 + 20 bits
                v = a << 24 | w
                return v >> 32 & 0x7F, v >> 4 & 0xFFFF
        raise TimeoutError("no status from the codec")


class Microwire(Commands):
    """Microwire host; `Eeprom93c46` style commands on top (16-bit words, 6-bit addresses)."""

    program = "microwire/host.tas"

    def __init__(self, dev, eng, cs, sk, si, so, hz=1_000_000):
        super().__init__(dev, eng)
        dev.load(eng, self.program, H=dev.clocks(2 * hz))
        dev.configure(eng, pin=pincfg(out_base=si, out_count=1, set_base=cs, set_count=1, in_base=so),
                      side=sidecfg(base=sk, bits=1), shift=shiftcfg(in_right=0, out_right=0),
                      mask=1 << cs | 1 << sk | 1 << si)
        self._start()

    def transfer(self, bits, nout, nin=0, wait_ready=False):
        cmd = int(wait_ready) << 31 | (nout - 1) << 24 | nin << 16
        return self._run([(cmd, 0), (bits << (32 - nout) & 0xFFFFFFFF, 1)])[0]

    def write_enable(self):
        self.transfer(0b1_00_110000, 9)

    def write(self, address, value):
        self.transfer((0b101 << 6 | address) << 16 | value, 25)

    def read(self, address, wait_ready=False):
        """The dummy 0 in front of the data comes with the last address bit, so 16 bits follow."""
        return self.transfer(0b110 << 6 | address, 9, 16, wait_ready)


class UsbPd(Driver):
    """USB Power Delivery messages on one CC pin (bidirectional pin, logic level)."""

    def __init__(self, dev, eng, cc):
        super().__init__(dev, eng)
        dev.load(eng, "usbpd/tx.tas")
        crc = crc_regs("CRC-32/ISO-HDLC")
        dev.configure(eng, pin=pincfg(set_base=cc, set_count=1), mask=1 << cc, lc=lccfg("bmc", cc),
                      lcdiv=dev.clocks(600_000), **{**crc, "cxor": 1})
        self._start()

    @staticmethod
    def header(kind, count=0, msg_id=0, source=True, dfp=True, rev=2):
        return kind | dfp << 5 | (rev - 1) << 6 | source << 8 | msg_id << 9 | count << 12

    def send(self, header, objects=()):
        halves = [header] + [h for o in objects for h in (o & 0xFFFF, o >> 16)]
        for w in [len(halves) - 1] + halves:
            self.dev.push(self.eng, w, tries=100_000)


class UsbPdPort(Driver):
    """USB Power Delivery port on one CC pin: sends, receives, acknowledges and repeats by itself
    (usbpd/port.tas). Use engine 0: its 16-word receive buffer holds the longest message.
    `source` and `dfp` are the roles this side acknowledges with. Timing constants are for 60 MHz."""

    def __init__(self, dev, eng, cc, source=False, dfp=False, rev=2):
        super().__init__(dev, eng)
        self.source, self.dfp, self.rev = source, dfp, rev
        self.msg_id, self.seen, self.inbox = 0, None, []
        dev.load(eng, "usbpd/port.tas", HDR=UsbPd.header(1, source=source, dfp=dfp, rev=rev),
                 TRIES0=4 if rev < 3 else 3)
        crc = crc_regs("CRC-32/ISO-HDLC")
        dev.configure(eng, pin=pincfg(set_base=cc, set_count=1, jmp_pin=27), side=sidecfg(edge_pin=cc),
                      mask=1 << cc, lc=lccfg("bmc", cc),
                      lcdiv=dev.clocks(600_000) | rxcfg(cc, align=1, eof_n=3),
                      **{**crc, "cxor": 1, "shift": shiftcfg(in_right=1, out_right=1)})
        self._start()

    def _word(self, tries):
        return self.dev.drain(self.eng, 1, tries=tries)[0]

    def _take(self, first):
        """One received message, given its first word. A repeat of the last one is dropped."""
        nib = b"".join(self._word(1000).to_bytes(4, "little") for _ in range(first // 4))
        halves = [sum(n << 4 * i for i, n in enumerate(nib[k:k + 4])) for k in range(0, len(nib), 4)]
        header, ident = halves[0], halves[0] >> 9 & 7
        if ident != self.seen:
            self.seen = ident
            self.inbox.append((header, [a | b << 16 for a, b in zip(halves[1::2], halves[2::2])]))

    def send(self, kind, objects=()):
        """Send a message with the next number. True if the other side acknowledged it."""
        header = UsbPd.header(kind, len(objects), self.msg_id, self.source, self.dfp, self.rev)
        halves = [header] + [h for o in objects for h in (o & 0xFFFF, o >> 16)]
        for w in [len(halves)] + halves:
            self.dev.push(self.eng, w, tries=10_000)
        while True:
            w = self._word(10_000)
            if w >> 31:
                self.msg_id = self.msg_id + 1 & 7
                return bool(w & 1)
            self._take(w)

    def receive(self, tries=10_000):
        """The next message: (header, objects)."""
        while not self.inbox:
            self._take(self._word(tries))
        return self.inbox.pop(0)


class IecController(Driver):
    """Commodore serial bus: controller and talker, all pins open drain. CLK is the pin after ATN."""

    LISTEN, SECOND, CLOSE, OPEN, UNLISTEN = 0x20, 0x60, 0xE0, 0xF0, 0x3F

    def __init__(self, dev, eng, atn, data):
        super().__init__(dev, eng)
        clk = atn + 1
        us = dev.clock_hz / 1e6
        dev.load(eng, "iec/controller.tas", TNE=round(1000 * us), TR=round(40 * us), TS=round(70 * us),
                 TV=round(60 * us), TB=round(100 * us))
        pins = 1 << atn | 1 << clk | 1 << data
        dev.configure(eng, pin=pincfg(out_base=data, out_count=1, set_base=atn, set_count=2, in_base=data),
                      side=sidecfg(base=clk, bits=1), shift=shiftcfg(out_right=1), mask=pins, od=pins)
        self._start()

    def _bytes(self, data, atn, eoi, release):
        n = len(data)
        for k, b in enumerate(data):
            end = int(k == n - 1)
            self.dev.push(self.eng, atn | (eoi & end) << 1 | b << 2 | (release & end) << 10)
            self.dev.drain(self.eng, 1, tries=10_000)

    def write(self, device, channel, data):
        """LISTEN + channel, the data (EOI on the last byte), UNLISTEN."""
        self._bytes([self.LISTEN | device, self.SECOND | channel], 1, 0, 0)
        self._bytes(data, 0, 1, 0)
        self._bytes([self.UNLISTEN], 1, 0, 1)


class CecInitiator(Driver):
    """HDMI-CEC messages on one open-drain pin."""

    def __init__(self, dev, eng, pin):
        super().__init__(dev, eng)
        dev.load(eng, "cec/initiator.tas", TICK=dev.clocks(20_000))
        dev.configure(eng, pin=pincfg(out_base=pin, out_count=1, set_base=pin, set_count=1, in_base=pin, jmp_pin=pin),
                      shift=shiftcfg(in_right=0, out_right=0), mask=1 << pin, od=1 << pin)
        self._start()

    def send(self, data):
        """Header byte (from << 4 | to) and up to 15 more. True if every byte was acknowledged."""
        data, go = bytes(data), int(data[0] & 15 == 15)
        words = [b << 24 | last << 23 | 1 << 22 | go << 21 | last << 20
                 for b, last in zip(data, [0] * (len(data) - 1) + [1])]
        # One word ahead: a byte that waits for the host would start with a shortened bit.
        for w in words[:2]:
            self.dev.push(self.eng, w, tries=100_000)
        for k, b in enumerate(data):
            r = self.dev.drain(self.eng, 1, tries=100_000)[0]
            if r >> 2 != b or r & 1 != go:
                for w in words[k + 2:]:                 # the engine drops the rest of the message
                    self.dev.push(self.eng, w, tries=100_000)
                return False
            for w in words[k + 2:k + 3]:
                self.dev.push(self.eng, w, tries=100_000)
        return True
