# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""The host-side API: load programs, configure engines, move data.

    from tessera import Tessera
    dev = Tessera()                         # simulated chip (golden model)
    dev = Tessera.serial("/dev/ttyACM0")    # real chip through the USB bridge
    dev.load(0, "uart/tx.tas", BIT=521)
    dev.configure(0, pin=pincfg(out_base=uo(1), out_count=1, set_base=uo(1), set_count=1),
                  shift=shiftcfg(out_right=1), mask=1 << uo(1))
    dev.start(0b001)
    dev.push(0, ord("H"))
"""

from .asm import assemble, assemble_file
from .regs import (CONFIG_REGS, E_RX, E_STATUS, E_TX, ID_VALUE, R_CAPS, R_CTRL, R_EVT,
                   R_GPIO_IN, R_GPIO_OE, R_GPIO_OUT, R_ID, R_IMEM_ADDR, R_IMEM_DATA, R_VERSION, R_HOSTCFG, R_LINK,
                   decode_status, ereg)
from .transport import ModelTransport, SerialTransport


PROGRAM_WORDS = 256        # an engine's program memory (CAPS reports it: info()["program_words"])


class TesseraError(Exception):
    pass


class Tessera:
    def __init__(self, transport=None):
        self.t = transport or ModelTransport()
        self.enabled = 0
        self.program_len = {}                    # words loaded per engine (load_data checks it)

    @classmethod
    def serial(cls, port, **kw):
        return cls(SerialTransport(port, **kw))

    @property
    def model(self):
        """The ChipModel when simulating (pins, recorders), else None."""
        return getattr(self.t, "model", None)

    @property
    def clock_hz(self):
        return self.t.clock_hz

    def clocks(self, hz):
        """Clocks per period of a frequency, e.g. dev.clocks(115200) bit time for UART."""
        return round(self.clock_hz / hz)

    # ---------------- chip ----------------
    def info(self):
        ident, ver, caps = self.t.read(R_ID), self.t.read(R_VERSION), self.t.read(R_CAPS)
        if ident != ID_VALUE:
            raise TesseraError(f"no Tessera found (ID {ident:#010x})")
        return dict(id="TES1", version=ver, engines=caps & 0xF, program_words=1 << ((caps >> 8) & 0xF),
                    rx_fifo_words=1 << ((caps >> 12) & 0xF), status_byte=bool((caps >> 16) & 1),
                    rx_fifo_words_others=1 << ((caps >> 20) & 0xF),
                    quad_link=bool((caps >> 17) & 1))

    def set_quad(self, on=True):
        """Quad host link (VERSION 5): 4 lanes each way, ~104 clocks per register access instead
        of ~344 (about 18.5 Mbit/s of words at 60 MHz). Takes uo[7:5] and ui[7:5] from the
        engines while on; the host side must be wired for it (host/pico2-bridge: Q command)."""
        if on and not (self.t.read(R_CAPS) >> 17) & 1:
            raise TesseraError("this chip has no quad host link (VERSION < 5)")
        if hasattr(self.t, "set_quad"):
            self.t.set_quad(bool(on))         # writes HOSTCFG in the old mode, then switches
        else:
            self.t.write(R_HOSTCFG, int(bool(on)))

    def rx_fifo_words(self, eng):
        """RX FIFO depth of one engine: 16 for engine 0, 4 for the others (CAPS)."""
        caps = self.t.read(R_CAPS)
        return 1 << (((caps >> 12) if eng == 0 else (caps >> 20)) & 0xF)

    def time(self):
        return self.t.read(0x02)

    # ---------------- programs ----------------
    def load(self, eng, program, **defines):
        """Load a program into engine `eng`: a bundled name ("uart/tx.tas"), a path, source
        text, or a list of words. Returns the words written."""
        if isinstance(program, (list, tuple)):
            words = list(program)
        elif "\n" in program:
            words = assemble(program, defines)
        else:
            words = assemble_file(program, **defines)
        if len(words) > PROGRAM_WORDS:
            raise TesseraError(f"program has {len(words)} words; an engine holds {PROGRAM_WORDS}")
        self.program_len[eng] = len(words)
        self.t.write(R_IMEM_ADDR, eng << 8)
        burst = getattr(self.t, "burst", None)
        if burst:
            burst(R_IMEM_DATA, words)
        else:
            for w in words:
                self.t.write(R_IMEM_DATA, w)
        return words

    def load_data(self, eng, word_addr, data):
        """Write bytes into an engine's memory from word `word_addr` on (byte 0 = bits 7:0, as
        `ldb` sees them). Programs read them with ld / ldb. Load the program first."""
        data = bytes(data)
        data += b"\0" * (-len(data) % 4)
        if word_addr < self.program_len.get(eng, 0):
            raise TesseraError(f"data at word {word_addr} would overwrite the program "
                               f"({self.program_len[eng]} words)")
        if word_addr + len(data) // 4 > PROGRAM_WORDS:
            raise TesseraError(f"{len(data)} bytes at word {word_addr} do not fit in {PROGRAM_WORDS} words")
        self.t.write(R_IMEM_ADDR, eng << 8 | word_addr)
        for k in range(0, len(data), 4):
            self.t.write(R_IMEM_DATA, int.from_bytes(data[k:k + 4], "little"))

    def link(self, routes):
        """Engine links: {source engine: destination engine}. The source's RX FIFO then feeds the
        destination's TX FIFO inside the chip; the host no longer sees either side. {} = none."""
        if not (self.t.read(R_CAPS) >> 19) & 1:
            raise TesseraError("this chip has no engine links (VERSION < 6)")
        self.t.write(R_LINK, sum((dst + 1) << (2 * src) for src, dst in routes.items()))

    def configure(self, eng, **regs):
        """Write engine configuration registers: pin side shift mask od lc lcdiv cpoly cinit
        ccfg cxor (see tessera.regs for the encoders). Registers are write-only on chip."""
        for k, v in regs.items():
            if k not in CONFIG_REGS:
                raise TesseraError(f"unknown engine register '{k}'")
            self.t.write(ereg(eng, CONFIG_REGS[k]), v)

    def start(self, enable_mask, restart_mask=None, flush_mask=0):
        """Enable engines; engines in restart_mask (default: the same) restart from PC 0;
        engines in flush_mask get both FIFOs emptied (a clean start for a new program)."""
        if restart_mask is None:
            restart_mask = enable_mask
        self.enabled = enable_mask
        self.t.write(R_CTRL, (flush_mask << 16) | (restart_mask << 8) | enable_mask)

    def flush(self, mask):
        """Empty the TX and RX FIFOs of the engines in mask; nothing else changes."""
        self.t.write(R_CTRL, (mask << 16) | self.enabled)

    def stop(self, mask=None):
        self.enabled &= ~(mask if mask is not None else 0xF)
        self.t.write(R_CTRL, self.enabled)

    # ---------------- data ----------------
    def status(self, eng):
        return decode_status(self.t.read(ereg(eng, E_STATUS)))

    def push(self, eng, word, tries=1000):
        """Write a word to the engine's TX FIFO (2 deep), waiting for space."""
        if hasattr(self.t, "push_words"):        # the bridge does the flow control itself
            self.t.push_words(eng, [word])
            return
        if hasattr(self.t, "frame"):             # host SPI v2: one frame per try
            for _ in range(tries * 4):
                st, _ = self.t.frame(ereg(eng, E_TX), word)
                if (st >> (7 - 2 * eng)) & 1:
                    return
            raise TesseraError(f"engine {eng}: TX FIFO stayed full")
        for _ in range(tries):
            if self.status(eng)["tx_count"] < 2:
                self.t.write(ereg(eng, E_TX), word)
                return
        raise TesseraError(f"engine {eng}: TX FIFO stayed full")

    def push_all(self, eng, words):
        """Write several words without a pause between them. Through the USB bridge they go in one
        command (up to 64 words): one push each would leave gaps of up to 2 ms on the line."""
        if hasattr(self.t, "push_words"):
            self.t.push_words(eng, words)
            return
        for w in words:
            self.push(eng, w)

    def pop(self, eng):
        return self.t.read(ereg(eng, E_RX))

    def drain(self, eng, n, tries=None):
        """Read n words from the engine's RX FIFO, polling as they arrive."""
        got, tries = [], tries or 100 * n + 100
        if hasattr(self.t, "drain_words"):
            try:
                return self.t.drain_words(eng, n, tries)
            except IOError as e:
                raise TesseraError(f"engine {eng}: {e}") from e
        if hasattr(self.t, "frame"):             # host SPI v2: pop and check in one frame
            for _ in range(2 * tries):
                if len(got) == n:
                    return got
                st, v = self.t.frame(ereg(eng, E_RX))
                if (st >> (6 - 2 * eng)) & 1:
                    got.append(v)
            raise TesseraError(f"engine {eng}: only {len(got)} of {n} words arrived")
        for _ in range(tries):
            if len(got) == n:
                break
            if self.status(eng)["rx_count"]:
                got.append(self.pop(eng))
        if len(got) != n:
            raise TesseraError(f"engine {eng}: only {len(got)} of {n} words arrived")
        return got

    def crc(self, eng):
        return self.t.read(ereg(eng, 0xE))

    def x(self, eng):
        return self.t.read(ereg(eng, 0xF))

    # ---------------- pins and events ----------------
    def gpio(self, out=None, oe=None):
        if oe is not None:
            self.t.write(R_GPIO_OE, oe)
        if out is not None:
            self.t.write(R_GPIO_OUT, out)
        return self.t.read(R_GPIO_IN)

    def events(self, value):
        self.t.write(R_EVT, value)

    def events_now(self):
        return self.t.read(R_EVT) & 0xFF

    def wait(self, clocks):
        self.t.wait_clocks(clocks)

    def close(self):
        self.t.close()
