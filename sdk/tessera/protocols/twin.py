# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""The chip compares two units, or a unit and a model, and finds the shortest sequence of steps to which
they answer differently (hunt/README.md). The three engines form a ring: a brain that knows no protocol
(debug/brain.tas), the hands on the unit under test, and a second opinion."""

from ..regs import crc_regs, lccfg, pincfg, rxcfg, shiftcfg, sidecfg


class SpiHands:
    """One step = one SPI transaction (mode 0). The step word is what goes on the wire, first bit in bit
    31. `commands`: {command byte: (bytes out, bytes in)}, bytes in = "n" for 1 + the low two bits of the
    step; the low four bits of the command bytes must differ. `writes`: commands after which the status
    register is read until the unit is no longer busy."""

    program = "debug/hands_spi.tas"

    def __init__(self, cs, sck, si, so, commands, hz=5_000_000, writes=()):
        self.pins, self.so, self.hz, self.commands = (cs, sck, si), so, hz, commands
        self.table = [7] * 16
        if len({c & 15 for c in commands}) != len(commands):
            raise ValueError("two commands share their low four bits")
        for c, (nout, nin) in commands.items():
            self.table[c & 15] = (8 * nout - 1) | (1 << 16 if nin == "n" else 8 * nin << 8) | (c in writes) << 17

    def start(self, dev, eng, role):
        cs, sck, si = self.pins
        dev.load(eng, self.program, H=dev.clocks(2 * self.hz), ROLE=role)
        dev.load_data(eng, 208, b"".join(v.to_bytes(4, "little") for v in self.table))
        dev.configure(eng, pin=pincfg(out_base=si, out_count=1, set_base=cs, set_count=1, in_base=self.so),
                      side=sidecfg(base=sck, bits=1), shift=shiftcfg(in_right=0, out_right=0),
                      mask=1 << cs | 1 << sck | 1 << si)

    def show(self, step):
        """A step as (bytes sent, number of bytes read)."""
        nout, nin = self.commands.get(step >> 24, (1, 0))
        return step.to_bytes(4, "big")[:nout], (step & 3) + 1 if nin == "n" else nin


class UartHands:
    """One step = 1 to 3 bytes sent on a UART, and the answer until the line is quiet for `quiet_us`."""

    program = "debug/hands_uart.tas"

    def __init__(self, tx, rx, baud=115200, quiet_us=300):
        self.tx, self.rx, self.baud, self.quiet_us = tx, rx, baud, quiet_us

    def start(self, dev, eng, role):
        dev.load(eng, self.program, BIT=dev.clocks(self.baud), ROLE=role,
                 WAIT=min(65535, round(self.quiet_us * dev.clock_hz / 4e6)))
        dev.configure(eng, pin=pincfg(out_base=self.tx, out_count=1, set_base=self.tx, set_count=1, in_base=self.rx,
                                      jmp_pin=self.rx), mask=1 << self.tx,
                      **{**crc_regs("CRC-32/ISO-HDLC"), "cxor": 1, "shift": shiftcfg(in_right=1, out_right=1)})

    @staticmethod
    def word(data):
        return len(data) | int.from_bytes(data, "little") << 8

    @staticmethod
    def show(step):
        return (step >> 8).to_bytes(3, "little")[:step & 3]


class LineHands:
    """One step = one frame in any line code: the sync byte and 1 to 3 bytes on `tx`, then the unit's frame
    from `rx`. `code` is a result of tessera.identify, or a dict with its table, k, toggle, align, idle and
    period (clocks per chip)."""

    program = "debug/hands_line.tas"

    def __init__(self, tx, rx, code, sync, quiet_us=100):
        self.tx, self.rx, self.code, self.sync, self.quiet_us = tx, rx, code, sync, quiet_us

    @staticmethod
    def receiver(code, rx, crc=0):
        """LC_DIV for a receiver of this code. A frame is over after more equal chips than any two symbols hold."""
        return round(code["period"]) | rxcfg(rx, align=code["align"], eof_n=min(15, 2 * code["k"] + 1), crc=crc)

    def start(self, dev, eng, role):
        c = self.code
        dev.load(eng, self.program, SYNC=self.sync, ROLE=role, WAIT=min(65535, round(self.quiet_us * dev.clock_hz / 4e6)))
        dev.configure(eng, pin=pincfg(jmp_pin=27), lc=lccfg((c["table"], c["k"], c["toggle"]), self.tx, idle=c["idle"]),
                      lcdiv=self.receiver(c, self.rx, crc=1), mask=1 << self.tx,
                      **{**crc_regs("CRC-32/ISO-HDLC"), "cxor": 1, "shift": shiftcfg(in_right=1, out_right=1)})

    word = staticmethod(UartHands.word)
    show = staticmethod(UartHands.show)

    @staticmethod
    def answer(word):
        """The bytes in an answer word, without the sync byte; None = more than 32 bits heard (a checksum)."""
        bits = word >> 24
        if bits > 32:
            return None
        return ((word & 0xFFFFFF) >> (32 - bits)).to_bytes(4, "little")[:max(0, bits - 8) // 8]


class SpiRamModel:
    """Second opinion without a second unit: a model of a serial RAM with a 16-bit address."""

    def __init__(self, size=256):
        self.size = size

    def start(self, dev, eng, role):
        dev.load(eng, "debug/model_spi_ram.tas", SIZE=self.size)
        dev.configure(eng, shift=shiftcfg(in_right=1, out_right=1))


def ask(dev, eng, hands, steps):
    """Do `steps` on one unit, without the brain, and return its answer words. Worth doing before a hunt: two units
    that both stay silent agree with each other, so TwinHunter would never find anything."""
    dev.stop(1 << eng)
    dev.link({})
    dev.flush(1 << eng)
    hands.start(dev, eng, 0)
    dev.start(1 << eng, 1 << eng, 1 << eng)
    out = []
    for s in steps:
        dev.push(eng, s)
        out.append(dev.drain(eng, 2, tries=100_000)[1])
    dev.stop(1 << eng)
    return out


class TwinHunter:
    """Finds the shortest sequence of steps that makes `unit` answer differently from `opinion` (hands on
    a known-good unit, or a model). Uses all three engines; the host has nothing to do until `found()`.

    `fixed`: step words that start every run and put the units in a known state.
    `random`: up to 8 (fixed bits, mask of random bits) for the random steps, picked evenly.
    `edits`: up to 3 masks that make a step simpler; dropping a step is always tried first.
    `trigger` rises at the wrong answer; the pin after it can pulse high for `reset_us` before every run,
    to reset the units or switch their power, followed by `recover_us`."""

    REPORT_WORD, FIRST_MIN = 140, 144
    FOUND, REPORT = 1, 2                            # event lines 0 and 1

    def __init__(self, dev, unit, opinion, random, fixed=(), edits=(), steps=28, trigger=9, seed=1, reset_us=0,
                 recover_us=0):
        fixed, random, edits = list(fixed), list(random), list(edits)
        if not steps or len(fixed) + steps > 256 - self.FIRST_MIN:
            raise ValueError(f"{256 - self.FIRST_MIN} steps at most, the fixed ones included")
        if not 1 <= len(random) <= 8 or len(edits) > 3:
            raise ValueError("1 to 8 kinds of random step and up to 3 edits")
        if any(not f & 0xFFFFFFFF for f, _ in random) or 0 in fixed:
            raise ValueError("a step word must not be 0")
        us = dev.clock_hz / 1e6
        self.dev, self.unit, self.nfixed = dev, unit, len(fixed)
        self.first = 256 - steps - len(fixed)
        dev.stop(7)
        dev.link({})
        dev.flush(7)
        unit.start(dev, 1, 0)
        opinion.start(dev, 2, 1)
        dev.load(0, "debug/brain.tas", FIRST=self.first, R=self.first + len(fixed), RST=round(reset_us * us),
                 REC=round(recover_us * us))
        kinds = [random[k % len(random)] for k in range(8)]
        words = [m for _, m in kinds] + [f for f, _ in kinds] + ([0] + edits + [0xFFFFFFFF] * 3)[:4] + [0] * 12
        words += [0] * (self.first - self.FIRST_MIN) + fixed
        dev.load_data(0, 112, b"".join(w.to_bytes(4, "little") for w in words))
        two = 3 if reset_us else 1
        dev.configure(0, pin=pincfg(set_base=trigger, set_count=2), shift=shiftcfg(in_right=1, out_right=1),
                      mask=two << trigger, cpoly=0x04C11DB7, cinit=seed or 1, ccfg=31, cxor=0)
        dev.events(0)
        self.routes = {0: 1, 1: 2, 2: 0}
        dev.link(self.routes)
        dev.start(7, 7, 7)

    def found(self):
        return bool(self.dev.events_now() & self.FOUND)

    def report(self):
        """The shortest case. The chip then repeats it for ever, for a scope on the trigger pin."""
        self.dev.link({})
        self.dev.events(self.FOUND | self.REPORT)
        w = self.dev.drain(0, 256 - self.REPORT_WORD, tries=100_000)
        self.dev.link(self.routes)
        self.dev.events(self.FOUND)
        steps = w[self.first - self.REPORT_WORD:]
        return dict(cases=w[0], runs=w[1], unit=w[2], opinion=w[3], fixed=steps[:self.nfixed],
                    steps=[v for v in steps[self.nfixed:] if v])
