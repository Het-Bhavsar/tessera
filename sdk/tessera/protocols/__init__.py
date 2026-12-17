# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Protocol drivers. Each one is a bundled program (tessera/programs) plus the engine
configuration that places it on pins; nothing here is hard-wired in silicon. A driver
loads its engine and starts it; several drivers can run at once on different engines.

    from tessera import Tessera
    from tessera.protocols import UartTx, SpiHost
    from tessera.regs import uo, ui
    dev = Tessera()
    uart = UartTx(dev, eng=0, tx=uo(1), baud=115200)
    uart.write(b"hi")
"""

from ..regs import crc_regs, lccfg, pincfg, rxcfg, shiftcfg, sidecfg


class Driver:
    program = None

    def __init__(self, dev, eng):
        self.dev, self.eng = dev, eng

    def _start(self):
        self.dev.start(self.dev.enabled | 1 << self.eng, restart_mask=1 << self.eng)


class UartTx(Driver):
    """8N1 transmitter. Every edge lands on an exact multiple of the bit time (absolute-time I/O)."""

    def __init__(self, dev, eng, tx, baud=115200):
        super().__init__(dev, eng)
        self.bit = dev.clocks(baud)
        if not 4 <= self.bit <= 0xFFFF:
            raise ValueError(f"baud {baud}: {self.bit} clocks per bit is out of range")
        dev.load(eng, "uart/tx.tas", BIT=self.bit)
        dev.configure(eng, pin=pincfg(out_base=tx, out_count=1, set_base=tx, set_count=1),
                      shift=shiftcfg(out_right=1), mask=1 << tx)
        self._start()

    def write(self, data):
        for b in bytes(data):
            self.dev.push(self.eng, b)


class UartRx(Driver):
    """8N1 receiver: samples mid-bit on an absolute-time grid started by the start bit."""

    def __init__(self, dev, eng, rx, baud=115200):
        super().__init__(dev, eng)
        self.bit = dev.clocks(baud)
        dev.load(eng, "uart/rx.tas", BIT=self.bit)
        dev.configure(eng, pin=pincfg(in_base=rx), shift=shiftcfg(in_right=1))
        self._start()

    def read(self, n):
        return bytes(w & 0xFF for w in self.dev.drain(self.eng, n))


class SpiHost(Driver):
    """SPI host, modes 0-3, MSB first, 8-bit frames, full duplex. Chip select is the
    host's (or a GPIO): assert it after this driver starts, once SCK rests at CPOL."""

    def __init__(self, dev, eng, mosi, sck, miso, hz=3_750_000, mode=0):
        super().__init__(dev, eng)
        cpol, cpha = mode >> 1, mode & 1
        self.half = max(3 + cpha, dev.clocks(2 * hz))
        if self.half > 16:
            raise ValueError("this program covers SCK >= clk/32; slower SPI needs a waitt-based program")
        dev.load(eng, "spi/host_cpha1.tas" if cpha else "spi/host.tas", HALF=self.half, CPOL=cpol)
        dev.configure(eng, pin=pincfg(out_base=mosi, out_count=1, in_base=miso),
                      side=sidecfg(base=sck, bits=1),
                      shift=shiftcfg(in_right=0, out_right=0, autopush=1, autopull=1,
                                     push_th=8, pull_th=8),
                      mask=(1 << mosi) | (1 << sck))
        self._start()

    def transfer(self, data):
        out = []
        for b in bytes(data):
            self.dev.push(self.eng, b << 24)
            out.append(self.dev.drain(self.eng, 1)[0] & 0xFF)
        return bytes(out)


class I2cHost(Driver):
    """I2C host write (START, address+W, one data byte, STOP), open drain, 100/400 kHz or any
    rate: SCL edges are on an absolute-time grid."""

    def __init__(self, dev, eng, sda, scl, hz=100_000):
        super().__init__(dev, eng)
        self.half = dev.clocks(2 * hz)
        dev.load(eng, "i2c/host_write.tas", H=self.half)
        dev.configure(eng, pin=pincfg(out_base=sda, out_count=1, set_base=sda, set_count=2, in_base=sda),
                      side=sidecfg(base=scl, bits=1), shift=shiftcfg(in_right=0, out_right=0),
                      mask=(1 << sda) | (1 << scl), od=(1 << sda) | (1 << scl))
        self._start()

    def write(self, addr7, byte):
        """Returns (address acknowledged, data acknowledged)."""
        self.dev.push(self.eng, ((addr7 << 1) << 24) | ((byte & 0xFF) << 16))
        acks = self.dev.drain(self.eng, 1)[0]
        return ((acks >> 1) & 1) == 0, (acks & 1) == 0


class Crc(Driver):
    """Any CRC up to 32 bits from configuration alone (one program for all of them)."""

    def __init__(self, dev, eng, preset="CRC-32/ISO-HDLC"):
        super().__init__(dev, eng)
        self.regs = crc_regs(preset)
        self.refin = self.regs["shift"] & 2

    def compute(self, data):
        data = bytes(data)
        self.dev.load(self.eng, "crc/crc_bytes.tas", COUNT=len(data) - 1)
        self.dev.configure(self.eng, **self.regs)
        self._start()
        for b in data:
            self.dev.push(self.eng, b if self.refin else b << 24)
        return self.dev.drain(self.eng, 1)[0]


class LineTx(Driver):
    """Stream words through the table-driven line coder: any coding in regs.LINE_CODES (or
    your own table), optional bit stuffing and a CRC tapped from the data bits.
    The engine holds 3 words (2-deep FIFO + shift register). Longer frames need the host to
    refill faster than the line drains: one SPI push takes ~1400 clocks, so keep a word's
    line time (32 x chips per bit x chip_clocks) above that, or send frames of <= 3 words."""

    def __init__(self, dev, eng, pin, code="manchester", chip_clocks=3, idle=0, stuff_n=0,
                 stuff_mode=0, crc=None):
        super().__init__(dev, eng)
        regs = dict(shift=shiftcfg(out_right=1, autopull=1, pull_th=32),
                    lc=lccfg(code, pin, idle=idle, crc_tap=int(crc is not None),
                             stuff_n=stuff_n, stuff_mode=stuff_mode),
                    lcdiv=chip_clocks, mask=1 << pin)
        if crc is not None:
            c = crc_regs(crc)
            regs.update(cpoly=c["cpoly"], cinit=c["cinit"], ccfg=c["ccfg"], cxor=c["cxor"])
        dev.load(eng, "line/stream.tas")
        dev.configure(eng, **regs)
        self.started = False

    def send(self, words):
        """Queue words (fills the 2-deep FIFO before starting so the line has no gap)."""
        words = list(words)
        for w in words[:2]:
            self.dev.push(self.eng, w)
        if not self.started:
            self._start()
            self.started = True
        for w in words[2:]:
            self.dev.push(self.eng, w)


class LineRx(Driver):
    """Receive through the line decoder: clock recovery, the same coding table, destuffing,
    end of frame after eof_n idle chips. Words arrive LSB first, 32 bits each."""

    def __init__(self, dev, eng, pin, code="manchester", chip_clocks=3, idle=0, stuff_n=0,
                 stuff_mode=0, align=0, eof_n=2):
        super().__init__(dev, eng)
        dev.load(eng, "rx/frame_rx.tas")
        dev.configure(eng, shift=shiftcfg(in_right=1),
                      lc=lccfg(code, 31, idle=idle, stuff_n=stuff_n, stuff_mode=stuff_mode),
                      lcdiv=chip_clocks | rxcfg(pin, align=align, eof_n=eof_n))
        self._start()

    def receive(self, nwords):
        return self.dev.drain(self.eng, nwords)


__all__ = ["UartTx", "UartRx", "SpiHost", "I2cHost", "Crc", "LineTx", "LineRx"]
