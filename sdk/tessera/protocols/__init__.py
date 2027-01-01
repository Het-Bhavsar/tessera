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
from ..device import TesseraError


class Driver:
    program = None

    def __init__(self, dev, eng):
        self.dev, self.eng = dev, eng
        # A new driver takes the engine over: stop whatever ran there and flush its FIFOs and
        # line buffers, so nothing the old program left behind reaches this protocol.
        dev.start(dev.enabled & ~(1 << eng), restart_mask=0, flush_mask=1 << eng)

    def _start(self):
        self.dev.start(self.dev.enabled | 1 << self.eng, restart_mask=1 << self.eng)

    def _run_program(self, text, regs):
        """Stop this engine, load a (generated) program and its registers, restart it."""
        self.dev.stop(1 << self.eng)
        self.dev.load(self.eng, text)
        self.dev.configure(self.eng, **regs)
        self._start()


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


class SpiTarget(Driver):
    """The chip as an SPI device in modes 0-3, MSB first, for an outside host on
    SCK <= 2.5 MHz. SCK must be the pin after MOSI. Received bytes queue in the RX FIFO
    (2 deep, read them with `received`); `reply` queues answer bytes for the next frame
    (at most 2 before the frame starts; 0x00 is sent when none is queued)."""

    program = "spi/target.tas"                 # CPHA = 0 (modes 0, 2)
    program_cpha1 = "spi/target_cpha1.tas"     # CPHA = 1 (modes 1, 3)

    @classmethod
    def program_for(cls, mode):
        return cls.program_cpha1 if mode & 1 else cls.program

    def __init__(self, dev, eng, mosi, sck, cs, miso, mode=0):
        super().__init__(dev, eng)
        if sck != mosi + 1:
            raise ValueError("SCK must be the pin right after MOSI")
        dev.load(eng, self.program_for(mode), **self.defines(sck, cs, mode))
        dev.configure(eng, **self.regs(mosi, cs, miso))
        self._start()

    @staticmethod
    def defines(sck, cs, mode=0):
        return dict(CPOL=mode >> 1, CS=cs, SCK=sck)

    @staticmethod
    def regs(mosi, cs, miso):
        return dict(pin=pincfg(out_base=miso, out_count=1, in_base=mosi, jmp_pin=cs),
                    shift=shiftcfg(in_right=0, out_right=0), mask=1 << miso)

    def reply(self, data):
        for b in bytes(data):
            self.dev.push(self.eng, b << 24)

    def received(self, n):
        return bytes(w & 0xFF for w in self.dev.drain(self.eng, n))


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


class Commands(Driver):
    """Base for command-stream programs: the host pushes commands, some of which produce a
    result word. Pushing never deadlocks: while the engine's TX FIFO is full, results are
    drained (the engine may be waiting to push one)."""

    def _run(self, cmds):
        """cmds: list of (word, produces_result). Returns the results in order."""
        out, pending = [], 0
        for word, res in cmds:
            while self.dev.status(self.eng)["tx_count"] >= 2:
                if pending and self.dev.status(self.eng)["rx_count"]:
                    out.append(self.dev.pop(self.eng))
                    pending -= 1
            self.dev.push(self.eng, word)
            pending += res
        if pending:
            out += self.dev.drain(self.eng, pending)
        return out


class I2cBus(Commands):
    """I2C host for any transaction: START, repeated START, write, read (ACK/NACK), STOP,
    with clock stretching. SCL runs at exactly `hz` when no target stretches it."""

    START, STOP, WRITE, READ = 0, 1, 2, 3
    program = "i2c/host.tas"

    def __init__(self, dev, eng, sda, scl, hz=100_000):
        super().__init__(dev, eng)
        self.half = dev.clocks(2 * hz)
        dev.load(eng, self.program, H=self.half)
        dev.configure(eng, **self.regs(sda, scl))
        self._start()

    @staticmethod
    def regs(sda, scl):
        return dict(pin=pincfg(out_base=sda, out_count=1, set_base=sda, set_count=2, in_base=sda),
                    side=sidecfg(base=scl, bits=1), shift=shiftcfg(in_right=0, out_right=0),
                    mask=(1 << sda) | (1 << scl), od=(1 << sda) | (1 << scl))

    @staticmethod
    def cmd(op, byte=0, nack=0):
        return op << 30 | nack << 29 | (byte & 0xFF) << 21

    @classmethod
    def commands(cls, addr7, write=b"", read=0):
        """START, address+W and `write` bytes, then (if read) a repeated START, address+R and
        `read` bytes (NACK on the last), STOP, as (command word, produces a result) pairs."""
        self = cls
        cmds = [(self.cmd(self.START), 0)]
        if write or not read:
            cmds.append((self.cmd(self.WRITE, addr7 << 1), 1))
            cmds += [(self.cmd(self.WRITE, b), 1) for b in bytes(write)]
            if read:
                cmds.append((self.cmd(self.START), 0))
        if read:
            cmds.append((self.cmd(self.WRITE, addr7 << 1 | 1), 1))
            cmds += [(self.cmd(self.READ, nack=int(i == read - 1)), 1) for i in range(read)]
        cmds.append((self.cmd(self.STOP), 0))
        return cmds

    @classmethod
    def results(cls, cmds, res):
        """(acks, data): one bool per written byte (address bytes included), bytes read."""
        nw = sum(1 for c, r in cmds if r and c >> 30 == cls.WRITE)
        return [(w & 1) == 0 for w in res[:nw]], bytes(w & 0xFF for w in res[nw:])

    def transaction(self, addr7, write=b"", read=0):
        cmds = self.commands(addr7, write, read)
        return self.results(cmds, self._run(cmds))

    def write(self, addr7, data):
        return self.transaction(addr7, write=data)[0]

    def read(self, addr7, n):
        acks, data = self.transaction(addr7, read=n)
        return data if acks[0] else None

    def read_reg(self, addr7, reg, n):
        acks, data = self.transaction(addr7, write=bytes([reg]), read=n)
        return data if all(acks) else None


class JtagHost(Commands):
    """JTAG (IEEE 1149.1) host: TCK, TMS and TDI out, TDO in. The engine runs one fixed
    program that clocks (TDI, TMS) pairs and captures TDO; the TAP state walks are built
    here. TDI must be the pin before TMS."""

    program = "jtag/host.tas"

    def __init__(self, dev, eng, tck, tms, tdi, tdo, hz=1_000_000):
        super().__init__(dev, eng)
        if tms != tdi + 1:
            raise ValueError("TMS must be the pin right after TDI")
        self.half = max(5, dev.clocks(2 * hz))
        dev.load(eng, self.program, HALF=self.half)
        dev.configure(eng, **self.regs(tck, tdi, tdo))
        self._start()

    @staticmethod
    def regs(tck, tdi, tdo):
        return dict(pin=pincfg(out_base=tdi, out_count=2, in_base=tdo),
                    side=sidecfg(base=tck, bits=1),
                    shift=shiftcfg(in_right=1, out_right=1, autopush=1, autopull=1,
                                   push_th=16, pull_th=32),
                    mask=(1 << tck) | (1 << tdi) | (1 << tdi + 1))

    # ---- sequences of (tms, tdi) cycles; each returns the indices to read TDO from ----
    @staticmethod
    def reset_seq():
        return [(1, 0)] * 5 + [(0, 0)]                      # Test-Logic-Reset, then Run-Test/Idle

    @staticmethod
    def scan_seq(value, n, ir=False):
        """From Run-Test/Idle: shift n bits of `value` (LSB first) through IR or DR and back
        to Run-Test/Idle. Returns (cycles, indices of the n TDO bits)."""
        head = [(1, 0), (1, 0), (0, 0), (0, 0)] if ir else [(1, 0), (0, 0), (0, 0)]
        body = [(int(i == n - 1), (value >> i) & 1) for i in range(n)]
        return head + body + [(1, 0), (0, 0)], list(range(len(head), len(head) + n))

    @staticmethod
    def words(cycles):
        """Pack cycles into 16-pair words, padding with Run-Test/Idle cycles (TMS = 0)."""
        cycles = list(cycles) + [(0, 0)] * (-len(cycles) % 16)
        out = []
        for k in range(0, len(cycles), 16):
            w = 0
            for i, (tms, tdi) in enumerate(cycles[k:k + 16]):
                w |= (tdi | tms << 1) << (2 * i)
            out.append(w)
        return out

    @staticmethod
    def tdo_bits(results):
        return [(w >> (16 + i)) & 1 for w in results for i in range(16)]

    def run(self, cycles):
        """Clock the cycles; returns the TDO bit of every cycle."""
        return self.tdo_bits(self._run([(w, 1) for w in self.words(cycles)]))

    def scan(self, value, n, ir=False):
        cycles, idx = self.scan_seq(value, n, ir)
        tdo = self.run(cycles)
        return sum(tdo[i] << k for k, i in enumerate(idx))

    def reset(self):
        self.run(self.reset_seq())

    def idcode(self):
        """After a reset the IDCODE (or BYPASS) register is selected: read 32 bits."""
        self.reset()
        return self.scan(0, 32)


class SwdHost(Commands):
    """Arm Serial Wire Debug host: SWCLK, and SWDIO on a uio pin (bidirectional, pull-up on
    the board). The engine moves bits; requests, turnarounds, ACK and parity live here."""

    program = "swd/host.tas"
    OK, WAIT, FAULT = 1, 2, 4

    def __init__(self, dev, eng, swclk, swdio, hz=1_000_000):
        super().__init__(dev, eng)
        self.half = max(5, dev.clocks(2 * hz))
        dev.load(eng, self.program, HALF=self.half)
        dev.configure(eng, **self.regs(swclk, swdio))
        self._start()

    @staticmethod
    def regs(swclk, swdio):
        return dict(pin=pincfg(out_base=swdio, out_count=1, set_base=swdio, set_count=1,
                               in_base=swdio),
                    side=sidecfg(base=swclk, bits=1), shift=shiftcfg(in_right=1, out_right=1),
                    mask=(1 << swclk) | (1 << swdio))

    # ---- command words ----
    @staticmethod
    def wr(value, n):
        return [((n - 1), 0), (value & ((1 << n) - 1), 0)]

    @staticmethod
    def rd(n):
        return [((n - 1) | 1 << 5, 1)]

    @staticmethod
    def request(ap, rnw, addr):
        a2, a3 = (addr >> 2) & 1, (addr >> 3) & 1
        par = (ap + rnw + a2 + a3) & 1
        return 1 | ap << 1 | rnw << 2 | a2 << 3 | a3 << 4 | par << 5 | 0 << 6 | 1 << 7

    @classmethod
    def connect_cmds(cls):
        """Line reset, JTAG-to-SWD switch, line reset, idle cycles."""
        ones = cls.wr(0xFFFFFFFF, 32) * 2
        return ones + cls.wr(0xE79E, 16) + ones + cls.wr(0, 8)

    @staticmethod
    def value(word, n):
        return word >> (32 - n)

    # ---- transactions ----
    def connect(self):
        self._run(self.connect_cmds())

    def _ack(self, ap, rnw, addr):
        res = self._run(self.wr(self.request(ap, rnw, addr), 8) + self.rd(4))
        return self.value(res[0], 4) >> 1                   # drop the turnaround bit

    def read(self, addr, ap=0):
        """Returns (ack, data, parity_ok); data is None unless ack == OK."""
        ack = self._ack(ap, 1, addr)
        if ack != self.OK:
            self._run(self.rd(1) + self.wr(0, 8))
            return ack, None, False
        d, p = self._run(self.rd(32) + self.rd(2))
        data, par = d, self.value(p, 2) & 1
        self._run(self.wr(0, 8))                            # idle cycles
        return ack, data, (bin(data).count("1") & 1) == par

    def write(self, addr, data, ap=0):
        ack = self._ack(ap, 0, addr)
        self._run(self.rd(1))                               # turnaround back to us
        if ack == self.OK:
            self._run(self.wr(data, 32) + self.wr(bin(data).count("1") & 1, 1))
        self._run(self.wr(0, 8))
        return ack


class Ps2Device(Driver):
    """The chip as a PS/2 keyboard or mouse: makes CLK, sends bytes as 11-bit frames with odd
    parity (computed by the CRC unit as a 1-bit CRC). Open-drain CLK and DATA on uio pins;
    CLK must be the pin after DATA."""

    program = "ps2/device.tas"

    def __init__(self, dev, eng, data, clk, hz=12_500):
        super().__init__(dev, eng)
        if clk != data + 1:
            raise ValueError("CLK must be the pin right after DATA")
        self.half = dev.clocks(2 * hz)
        dev.load(eng, self.program, H=self.half, H2=self.half // 2)
        dev.configure(eng, **self.regs(data, clk))
        self._start()

    @staticmethod
    def regs(data, clk):
        m = (1 << data) | (1 << clk)
        return dict(pin=pincfg(out_base=data, out_count=1, set_base=data, set_count=2, in_base=data),
                    side=sidecfg(base=clk, bits=1), shift=shiftcfg(out_right=1), mask=m, od=m,
                    cpoly=1, cinit=1, ccfg=0, cxor=0)

    def send(self, data):
        for b in bytes(data):
            self.dev.push(self.eng, b)


class Ps2Host(Driver):
    """The chip as a PS/2 host: reads a keyboard or mouse (the device makes the clock) and
    sends it commands (`command`). Drives the bus only while sending, so it can share the pins
    with a Ps2Device engine. CLK must be the pin after DATA."""

    program = "ps2/host.tas"
    INH = 6600                       # inhibit before a command: 110 us at 60 MHz

    def __init__(self, dev, eng, data, clk):
        super().__init__(dev, eng)
        if clk != data + 1:
            raise ValueError("CLK must be the pin right after DATA")
        dev.load(eng, self.program, INH=self.INH)
        dev.configure(eng, **self.regs(data))
        self._start()

    @staticmethod
    def regs(data):
        m = 3 << data
        return dict(pin=pincfg(out_base=data, out_count=1, set_base=data, set_count=2,
                               in_base=data, jmp_pin=30),
                    shift=shiftcfg(in_right=1, out_right=1), mask=m, od=m,
                    cpoly=1, cinit=1, ccfg=0, cxor=0)

    def command(self, byte):
        """Send one command byte (the answer bytes arrive through `read`)."""
        self.dev.push(self.eng, byte & 0xFF)

    def read(self, n):
        """n frames as (byte, start_ok, parity_ok, stop_ok)."""
        from ..decode import ps2_word
        return [ps2_word(w) for w in self.dev.drain(self.eng, n)]


class CanTx(Driver):
    """CAN 2.0A data-frame transmitter with arbitration. The SDK compiles the frame's fields
    into a program; the chip waits for bus idle (11 recessive bits), computes the CRC-15,
    inserts the stuff bits (line coder, CAN mode), drives the open-drain bus, and during the
    arbitration field (SOF, identifier, RTR, with their stuff bits) checks every recessive bit
    it sends at 75 % of the bit: if the bus is dominant it has lost, so it stops driving at
    once, pushes 2, waits for the bus to go idle and sends the frame again. At the end it
    samples the ACK slot and pushes 0 (acknowledged) or 1. `send` returns True when the frame
    was acknowledged; `lost` counts lost arbitrations."""

    D = 2            # measured: `wait lcidle` passes D clocks before the CRC delimiter starts
                     # as seen by the bus, so the ACK is sampled exactly 75 % into its slot
    A = 4            # first arbitration sample: 3/4 bit + A clocks after `set t` (input sync)

    def __init__(self, dev, eng, tx, rx, bitrate=500_000):
        super().__init__(dev, eng)
        self.tx, self.rx, self.bit = tx, rx, dev.clocks(bitrate)
        self.lost = 0

    @staticmethod
    def frame_bits(ident, data):
        bits = [0] + [(ident >> (10 - i)) & 1 for i in range(11)] + [0, 0, 0]
        bits += [(len(data) >> (3 - i)) & 1 for i in range(4)]
        for byte in bytes(data):
            bits += [(byte >> (7 - i)) & 1 for i in range(8)]
        return bits

    @staticmethod
    def arbitration_wire(bits):
        """Wire bits of SOF..RTR (13 bits) with the stuff bits CAN inserts between them."""
        wire, run, last = [], 0, None
        for i, b in enumerate(bits[:13]):
            wire.append(b)
            run = run + 1 if b == last else 1
            last = b
            if run == 5 and i < 12:
                wire.append(1 - b)
                run, last = 1, 1 - b
        return wire

    @classmethod
    def program_text(cls, ident, data, bit):
        from ..frames import FrameProgram
        bits = cls.frame_bits(ident, data)
        p = FrameProgram(msb_first=True)
        p.emit("set pins, 1")
        p.emit("set pindirs, 1")
        p.label("frame")                            # wait for 11 recessive bits (bus idle), looking
        p.emit("set y, 21")                         # twice a bit: once a bit can step over an ACK
        p.label("idl")
        p.emit(f"set t, {bit // 2}")
        p.emit("waitt 0")
        p.emit("jmp pin, rec")
        p.emit("jmp frame")
        p.label("rec")
        p.emit("jmp y--, idl")
        p.emit("lc flush")
        p.emit("crcinit")
        p.line(bits[:32], crc=True)                 # SOF .. queued before the coder starts
        p.emit(f"set t, {(3 * bit) // 4 + cls.A}")
        p.emit("lc on")
        for k, b in enumerate(cls.arbitration_wire(bits)):
            p.emit(f"waitt {bit}")                  # 75 % into wire bit k
            if b:                                   # we send recessive: is the bus recessive?
                p.emit(f"jmp pin, a{k}")
                p.emit("jmp lost")
                p.label(f"a{k}")
        if len(bits) > 32:
            p.line(bits[32:], crc=True)
        p.emit("mov x, crc")
        p.emit("shl x, 17")                         # CRC-15 to the top: sent MSB first
        p.emit("mov osr, x")
        p.emit("out line, 15")
        p.emit("wait 1 lcidle")                     # end of the CRC (and its stuff bit)
        p.emit(f"set t, {bit + (3 * bit) // 4 + cls.D}")
        p.emit("waitt 0")                           # 75 % into the ACK slot
        p.emit("in pins, 1")                        # 0 = someone acknowledged
        p.emit("push block")
        p.label("done")
        p.emit("jmp done")
        p.label("lost")                             # another node won: stop driving now
        p.emit("lc off")
        p.emit("set x, 2")
        p.emit("mov isr, x")
        p.emit("push block")
        p.emit("jmp frame")                         # send again once the bus is idle
        return p.text(f"; CAN frame id {ident:#x}, {len(data)} data bytes (generated)\n")

    @staticmethod
    def regs(tx, rx, bit):
        return dict(pin=pincfg(set_base=tx, set_count=1, in_base=rx, jmp_pin=rx),
                    shift=shiftcfg(out_right=0, in_right=0),
                    lc=lccfg("nrz", tx, idle=1, stuff_n=5, stuff_mode=1), lcdiv=bit,
                    mask=1 << tx, od=1 << tx,
                    **{k: v for k, v in crc_regs("CRC-15/CAN").items() if k != "shift"})

    @staticmethod
    def result(words):
        """(acked, lost) from the words one frame pushed (2 per lost arbitration, then 0/1)."""
        return words[-1] == 0, words.count(2)

    def send(self, ident, data):
        self._run_program(self.program_text(ident, data, self.bit),
                          self.regs(self.tx, self.rx, self.bit))
        words = []
        while not words or words[-1] == 2:
            words += self.dev.drain(self.eng, 1)
        acked, lost = self.result(words)
        self.lost += lost
        return acked


class CanRx(Driver):
    """CAN 2.0A receiver that acknowledges good frames (CRC-15 from the CRC unit tapping the
    line decoder). Can share the bus pin with a CanTx engine (ACK pin = any open-drain pin
    on the bus net, or the same pin)."""

    program = "can/rx.tas"
    L = 9            # clocks from the middle of a bit on the pin to `in line` returning

    def __init__(self, dev, eng, rx, ack, bitrate=500_000):
        super().__init__(dev, eng)
        self.bit = dev.clocks(bitrate)
        dev.load(eng, self.program, BIT=self.bit, L=self.L)
        dev.configure(eng, **self.regs(rx, ack, self.bit))
        self._start()

    @staticmethod
    def regs(rx, ack, bit):
        c = crc_regs("CRC-15/CAN")
        return dict(pin=pincfg(set_base=ack, set_count=1),
                    shift=shiftcfg(in_right=0),
                    lc=lccfg("nrz", 31, idle=1, stuff_n=5, stuff_mode=1),
                    lcdiv=bit | rxcfg(rx, crc=1), mask=1 << ack, od=1 << ack,
                    cpoly=c["cpoly"], cinit=c["cinit"], ccfg=c["ccfg"], cxor=c["cxor"])

    @staticmethod
    def words_for(header):
        return 3 + (min(header & 15, 8) >= 4)

    @staticmethod
    def unpack(words):
        """(id, data, crc_ok) from one frame's words (see can/rx.tas)."""
        flip = lambda b: int(f"{b:08b}"[::-1], 2)
        hdr = words[0]
        ident, dlc = (hdr >> 7) & 0x7FF, min(hdr & 15, 8)
        data = b""
        if dlc >= 4:
            data = bytes(flip(b) for b in words[1].to_bytes(4, "little"))
        rest = dlc - len(data)
        if rest:
            data += bytes(flip(b) for b in (words[-2] & ((1 << 8 * rest) - 1)).to_bytes(rest, "big"))
        return ident, data, words[-1] == 0

    def receive(self):
        hdr = self.dev.drain(self.eng, 1)
        return self.unpack(hdr + self.dev.drain(self.eng, self.words_for(hdr[0]) - 1))


class UsbTx(Driver):
    """USB 1.x/2.0 packet transmitter, low speed (1.5 Mbit/s) or full speed (12 Mbit/s), on a
    D+/D- pair driven as a differential pair by the line coder: SYNC, PID, token fields or
    data, CRC5 / CRC16 from the CRC unit, NRZI and bit stuffing from the line coder, and an
    EOP (two bit times of SE0, then J) timed on the absolute timebase. Each packet is compiled
    into a program (the host link is too slow to stream USB). Pins: `pin` and `pin + 1` are
    D+ and D- at full speed, D- and D+ at low speed (so that line level 1 is J).
    Logic levels only: a real bus needs a USB transceiver or matching resistors."""

    C = 1            # measured: aligns the EOP start with the end of the last bit
    SPEEDS = {"full": 12_000_000, "low": 1_500_000}

    def __init__(self, dev, eng, pin, speed="full"):
        super().__init__(dev, eng)
        self.pin, self.bit = pin, dev.clocks(self.SPEEDS[speed])

    @classmethod
    def program_text(cls, bit, pid, addr=None, endp=None, data=None):
        from ..decode import lsb_bits, stuff, usb_packet_bits
        from ..frames import FrameProgram
        pkt = usb_packet_bits(pid, addr, endp, data)
        head = [0, 0, 0, 0, 0, 0, 0, 1] + pkt[:8]                # SYNC + PID
        if addr is not None:
            body = lsb_bits(addr, 7) + lsb_bits(endp, 4)
            width = 5
        elif data is not None:
            body = [b for byte in bytes(data) for b in lsb_bits(byte, 8)]
            width = 16
        else:
            body, width = [], 0
        nwire = len(stuff(head + pkt[8:], 6, 0))                # bit times, stuff bits included
        p = FrameProgram(msb_first=False)
        p.emit("set pins, 1")                                   # J while the coder is off
        p.emit(f"set t, {4 * bit}")
        p.emit("waitt 0")                                       # bus idle (J) before SYNC
        p.emit("lc flush")                                      # coder line starts at J
        p.emit("crcinit")
        p.line(head)                                            # preload SYNC + PID
        p.emit(f"set t, {nwire * bit + cls.C}")
        p.emit("lc on")
        if width:                                               # also with no data: the CRC still goes out
            p.line(body, crc=True)
            p.emit("mov x, crc")
            p.emit("mov osr, x")
            p.emit(f"out line, {width}")
        p.emit("set pins, 0")                                   # SE0, shown when the coder stops
        p.emit(f"waitt {2 * bit}")                              # end of the last bit
        p.emit("lc off")                                        # EOP: SE0 ...
        p.emit(f"waitt {bit}")
        p.emit("set pins, 1")                                   # ... then J
        p.emit("waitt 0")
        p.emit("push block")
        p.label("done")
        p.emit("jmp done")
        return p.text(f"; USB packet PID {pid:#x} (generated)\n"), width

    @staticmethod
    def regs(pin, bit, width):
        r = dict(pin=pincfg(set_base=pin, set_count=2), shift=shiftcfg(out_right=1),
                 lc=lccfg("nrzi", pin, idle=1, diff=1, stuff_n=6, stuff_mode=0), lcdiv=bit,
                 mask=3 << pin)
        if width:
            c = crc_regs("CRC-5/USB" if width == 5 else "CRC-16/USB")
            r.update(cpoly=c["cpoly"], cinit=c["cinit"], ccfg=c["ccfg"], cxor=c["cxor"])
        return r

    def send(self, pid, addr=None, endp=None, data=None):
        text, width = self.program_text(self.bit, pid, addr, endp, data)
        self._run_program(text, self.regs(self.pin, self.bit, width))
        self.dev.drain(self.eng, 1)

    def token(self, name, addr, endp):
        self.send({"OUT": 0x1, "IN": 0x9, "SETUP": 0xD}[name], addr=addr, endp=endp)

    def data(self, data, pid=0x3):
        self.send(pid, data=data)

    def handshake(self, name="ACK"):
        self.send({"ACK": 0x2, "NAK": 0xA, "STALL": 0xE}[name])


def need_deep_rx(dev, eng, who):
    """USB and Ethernet receivers need the 16-word RX FIFO, which only engine 0 has."""
    if dev.rx_fifo_words(eng) < 16:
        raise TesseraError(f"{who} needs a 16-word RX FIFO: use engine 0 "
                           f"(engine {eng} has {dev.rx_fifo_words(eng)} words)")


class UsbRx(Driver):
    """USB 1.x/2.0 packet receiver, low or full speed: the line decoder undoes NRZI and bit
    stuffing with clock recovery; whole packets, up to the 64-byte full-speed maximum (see
    usb/rx.tas: words stream through the 16-word RX FIFO, so keep calling `receive`). `pin` is the
    line that is high for J: D+ at full speed, D- at low speed. `receive` returns one packet
    as a dict: pid, name, pid_ok, and addr/endp + crc_ok (tokens) or data + crc_ok (data)."""

    program = "usb/rx.tas"

    def __init__(self, dev, eng, pin, speed="full"):
        super().__init__(dev, eng)
        need_deep_rx(dev, eng, "UsbRx")
        self.bit = dev.clocks(UsbTx.SPEEDS[speed])
        dev.load(eng, self.program, TAIL=4 * self.bit)
        dev.configure(eng, **self.regs(pin, self.bit))
        self._start()

    @staticmethod
    def regs(pin, bit):
        return dict(pin=pincfg(in_base=pin, jmp_pin=24), shift=shiftcfg(in_right=0),
                    lc=lccfg("nrzi", 31, idle=1, stuff_n=6, stuff_mode=0),
                    lcdiv=bit | rxcfg(pin, eof_n=8))

    @staticmethod
    def word_bytes(w):
        k = (w.bit_length() - 1) // 8
        return [(w >> (8 * (k - 1 - i))) & 0xFF for i in range(k)], k < 3

    @classmethod
    def parse(cls, words):
        from ..decode import USB_PIDS, lsb_bits, usb_residual_ok
        if words == [0] or (words and words[-1] == 0):
            return {"overflow": True}
        by = []
        for w in words:
            by += cls.word_bytes(w)[0]
        if len(by) < 2 or by[0] != 0x80:
            return {"sync_ok": False, "bytes": bytes(by)}
        pid = by[1] & 0xF
        pkt = dict(pid=pid, name=USB_PIDS.get(pid, "?"), pid_ok=(by[1] >> 4) == (~pid & 0xF),
                   crc_ok=None)
        rest = by[2:]
        if pkt["name"] in ("OUT", "IN", "SETUP", "SOF"):
            body = [b for x in rest[:2] for b in lsb_bits(x, 8)][:16]
            pkt["addr"] = sum(b << i for i, b in enumerate(body[:7]))
            pkt["endp"] = sum(b << i for i, b in enumerate(body[7:11]))
            pkt["crc_ok"] = len(rest) >= 2 and usb_residual_ok(body, 5)
        elif pkt["name"] in ("DATA0", "DATA1"):
            for n in range(len(rest) - 3, -1, -1):     # at least one byte of EOP junk after
                bits = [b for x in rest[:n + 2] for b in lsb_bits(x, 8)]
                if usb_residual_ok(bits, 16):
                    pkt["data"], pkt["crc_ok"] = bytes(rest[:n]), True
                    break
            else:
                pkt["data"], pkt["crc_ok"] = None, False
        return pkt

    def receive(self, tries=400):
        words = []
        for _ in range(tries):
            w = self.dev.drain(self.eng, 1, tries=tries)[0]
            words.append(w)
            if w == 0 or self.word_bytes(w)[1]:
                return self.parse(words)
        raise TesseraError("no end of packet")


class EthTx(Driver):
    """10BASE-T Ethernet transmitter (IEEE 802.3 clause 14, logic level): Manchester at
    10 Mbit/s from the line coder (3 clocks per chip at 60 MHz), preamble, SFD, the frame,
    the FCS from the CRC unit (CRC-32), TP_IDL (the line held positive for 2.5 bit times after
    the last bit cell), then normal link pulses (100 ns) every `nlp_interval` clocks (16 ms =
    960000). TD+ / TD- are `pin` / `pin + 1`: a differential pair from the coder during the
    frame, both low (0 V) when idle. A real link needs a line driver and magnetics.
    Each frame is compiled into a program (the host link cannot stream 10 Mbit/s)."""

    C = 1            # measured: switches the coder off exactly at the end of the last bit
    TPIDL = 15       # measured: the line stays positive 2.5 bit times after the last bit cell

    def __init__(self, dev, eng, pin, nlp_interval=960_000):
        super().__init__(dev, eng)
        self.pin, self.nlp = pin, nlp_interval

    @staticmethod
    def frame_bytes(dst, src, ethertype, payload):
        body = bytes(dst) + bytes(src) + ethertype.to_bytes(2, "big") + bytes(payload)
        return body + bytes(max(0, 60 - len(body)))             # pad to 64 bytes with FCS

    @classmethod
    def program_text(cls, body, nlp_interval=960_000):
        from ..decode import lsb_bits
        from ..frames import FrameProgram
        bit = 6
        if len(body) > 120:
            raise ValueError("this frame does not fit in 256 instructions")
        pre = [b for byte in b"\x55" * 7 + b"\xd5" for b in lsb_bits(byte, 8)]
        data = [b for byte in body for b in lsb_bits(byte, 8)]
        p = FrameProgram(msb_first=False)
        p.emit("set pins, 0")                                    # idle: TD+ = TD- = 0
        p.emit("set pindirs, 3")                                 # on uio pins: drive the idle too
        p.emit("lc flush")                                       # coder line = 0, the level of
        p.emit("crcinit")                                        # the first chip: no glitch
        p.line(pre[:32])
        p.emit(f"set t, {(len(pre) + len(data) + 32) * bit + cls.C}")
        p.emit("lc on")                                          # preamble starts at once
        p.line(pre[32:])
        p.line(data, crc=True)
        p.emit("mov x, crc")                                     # FCS, LSB first
        p.emit("mov osr, x")
        p.emit("out line, 32")
        p.emit("set pins, 1")                                    # TD+ high, TD- low: TP_IDL
        p.emit(f"waitt {cls.TPIDL}")                             # end of the last bit cell
        p.emit("lc off")                                         # positive for 2.5 bit times
        p.emit("waitt 0")
        p.emit("set pins, 0")                                    # then 0 V
        p.emit("push block")
        sub = max(1, nlp_interval // 16)
        p.label("nlp")
        p.emit("set y, 15")                                      # wait one interval ...
        p.label("gap")
        p.emit(f"set t, {sub}")
        p.emit("waitt 0")
        p.emit("jmp y--, gap")
        p.emit("set pins, 1")                                    # ... then a link pulse:
        p.emit(f"set t, {bit - 2}")                              # TD+ high for 100 ns
        p.emit("waitt 0")
        p.emit("set pins, 0")
        p.emit("jmp nlp")
        return p.text("; 10BASE-T frame (generated)\n")

    @staticmethod
    def regs(pin):
        c = crc_regs("CRC-32/ISO-HDLC")
        return dict(pin=pincfg(set_base=pin, set_count=2), shift=shiftcfg(out_right=1),
                    lc=lccfg("manchester", pin, idle=0, diff=1), lcdiv=3, mask=3 << pin,
                    cpoly=c["cpoly"], cinit=c["cinit"], ccfg=c["ccfg"], cxor=c["cxor"])

    def send(self, dst, src, ethertype, payload):
        """Send one frame, then keep sending link pulses until the next frame."""
        body = self.frame_bytes(dst, src, ethertype, payload)
        self._run_program(self.program_text(body, self.nlp), self.regs(self.pin))
        self.dev.drain(self.eng, 1)
        return body


class EthRx(Driver):
    """10BASE-T receiver (logic level) with the FCS checked on chip. `pin` carries RD
    (high = positive).

    whole=False (eth/rx.tas): each frame's first 64 bytes (all of a minimum-size frame, or every
    header of a longer one), its length and the FCS check; works on either host link.
    whole=True (eth/rx_full.tas): every byte of every frame, streamed 3 per word; needs the quad
    host link (`dev.set_quad()`), which carries ~18.5 Mbit/s against the ~13.3 Mbit/s of words a
    10 Mbit/s frame makes. On one lane, frames above ~120 bytes overflow.
    inverted=True: `pin` is low for positive and may rest high (a line receiver with RD+ and RD-
    swapped). Configuration only: the program arms inside the first low pulse instead of before it.

    `receive` returns dict(dst, src, ethertype, head, length, fcs_ok); head is the first
    min(64, length) bytes (whole=False) or the whole frame, FCS included (whole=True)."""

    WORDS = 16                       # head words per frame (.define WORDS in eth/rx.tas)
    RESIDUE = 0x2144DF1C             # CRC-32/ISO-HDLC over data + a correct FCS

    def __init__(self, dev, eng, pin, whole=False, inverted=False):
        super().__init__(dev, eng)
        self.whole = whole
        need_deep_rx(dev, eng, "EthRx")
        self.program = "eth/rx_full.tas" if whole else "eth/rx.tas"
        dev.load(eng, self.program)
        dev.configure(eng, **self.regs(pin, inverted))
        self._start()

    program = "eth/rx.tas"
    program_whole = "eth/rx_full.tas"

    @staticmethod
    def regs(pin, inverted=False):
        c = crc_regs("CRC-32/ISO-HDLC")
        return dict(pin=pincfg(in_base=pin, jmp_pin=24), shift=shiftcfg(in_right=0, out_right=1),
                    lc=lccfg("manchester", 31), lcdiv=3 | rxcfg(pin, align=1, eof_n=4, inv=int(inverted)),
                    cpoly=c["cpoly"], cinit=c["cinit"], ccfg=c["ccfg"], cxor=c["cxor"])

    @staticmethod
    def _fields(head, length, fcs_ok):
        return dict(dst=head[:6], src=head[6:12], ethertype=int.from_bytes(head[12:14], "big"),
                    head=head, length=length, fcs_ok=fcs_ok)

    @classmethod
    def unpack(cls, words):
        """The WORDS + 2 words of one frame from eth/rx.tas."""
        n = cls.WORDS
        length = words[n]
        head = b"".join(w.to_bytes(4, "big") for w in words[:n])[:min(4 * n, length)]
        return cls._fields(head, length, words[n + 1] == cls.RESIDUE)

    @classmethod
    def unpack_whole(cls, words):
        """The words of one frame from eth/rx_full.tas: data words (3 bytes under a marker, the
        last with fewer), then the CRC residue."""
        data = b""
        for w in words[:-1]:
            data += bytes(UsbRx.word_bytes(w)[0])
        return cls._fields(data, len(data), words[-1] == cls.RESIDUE)

    @staticmethod
    def whole_done(words):
        """True once `words` holds a whole frame (the short last data word, then the residue)."""
        return len(words) >= 2 and UsbRx.word_bytes(words[-2])[1]

    def receive(self, tries=2000):
        if not self.whole:
            return self.unpack(self.dev.drain(self.eng, self.WORDS + 2))
        words = []
        while not self.whole_done(words):
            words += self.dev.drain(self.eng, 1, tries=tries)
            if len(words) > 700:
                raise TesseraError("no end of frame")
        return self.unpack_whole(words)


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
    refill faster than the line drains: one SPI push takes ~344 clocks (host SPI v2), so keep a word's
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
    end of frame after eof_n idle chips. Words arrive LSB first, 32 bits each.
    Keep eof_n above the longest run of equal chips in the data (Manchester: 2). At exactly 2, a
    level that lasts one clock too long, as real pads make it, ends the frame."""

    def __init__(self, dev, eng, pin, code="manchester", chip_clocks=3, idle=0, stuff_n=0,
                 stuff_mode=0, align=0, eof_n=3):
        super().__init__(dev, eng)
        dev.load(eng, "rx/frame_rx.tas")
        dev.configure(eng, shift=shiftcfg(in_right=1),
                      lc=lccfg(code, 31, idle=idle, stuff_n=stuff_n, stuff_mode=stuff_mode),
                      lcdiv=chip_clocks | rxcfg(pin, align=align, eof_n=eof_n))
        self._start()

    def receive(self, nwords):
        return self.dev.drain(self.eng, nwords)


# ---------------- added 18 Dec 2026, after the RTL was finished (firmware only) ----------------

class Ws2812(Driver):
    """WS2812 / NeoPixel LED chain. The coding is the `ws2812` entry of the line-coder table
    (3 chips per bit: 100 = 0, 110 = 1), not a hardware block: the engine just streams 24-bit
    words into the coder. `show` sends one colour per LED and waits for the latch time."""

    program = "ws2812/tx.tas"

    def __init__(self, dev, eng, pin, chip_ns=400, latch_us=300):
        super().__init__(dev, eng)
        self.chip = round(dev.clock_hz * chip_ns / 1e9)
        self.latch = round(dev.clock_hz * latch_us / 1e6)
        dev.load(eng, self.program)
        dev.configure(eng, **self.regs(pin, self.chip))
        self.started = False

    @staticmethod
    def regs(pin, chip):
        return dict(pin=pincfg(jmp_pin=30), shift=shiftcfg(out_right=0),
                    lc=lccfg("ws2812", pin, idle=0), lcdiv=chip, mask=1 << pin)

    @staticmethod
    def word(rgb):
        r, g, b = rgb
        return (g & 0xFF) << 24 | (r & 0xFF) << 16 | (b & 0xFF) << 8

    def show(self, colors):
        words = [self.word(c) for c in colors]
        if hasattr(self.dev.t, "push_words"):   # USB bridge: a round trip outlasts the FIFO, so start
            if not self.started:                # first and send all words in one command (up to 64)
                self._start()
                self.started = True
            self.dev.t.push_words(self.eng, words)
            words = []
        for w in words[:2]:                  # fill the FIFO first: no gap on the line
            self.dev.push(self.eng, w)
        if not self.started:
            self._start()
            self.started = True
        for w in words[2:]:
            self.dev.push(self.eng, w)
        while True:
            st = self.dev.status(self.eng)
            if st["tx_count"] == 0 and st["lc_idle"] and st["stalled"]:
                break
            self.dev.wait(200)
        self.dev.wait(self.latch)


class DmxTx(Driver):
    """DMX512 transmitter: BREAK, MARK AFTER BREAK, start code and slots, 250 kbit/s 8N2."""

    program = "dmx/tx.tas"

    def __init__(self, dev, eng, tx, break_us=176, mab_us=12):
        super().__init__(dev, eng)
        us = dev.clock_hz / 1e6
        dev.load(eng, self.program, BIT=dev.clocks(250_000), BRK=round(break_us * us),
                 MAB=round(mab_us * us))
        dev.configure(eng, **self.regs(tx))
        self._start()

    @staticmethod
    def regs(tx):
        return dict(pin=pincfg(out_base=tx, out_count=1, set_base=tx, set_count=1),
                    shift=shiftcfg(out_right=1), mask=1 << tx)

    @staticmethod
    def words(slots, start_code=0):
        return [0x100 | start_code] + [v & 0xFF for v in slots]

    def send(self, slots, start_code=0):
        for w in self.words(slots, start_code):
            self.dev.push(self.eng, w)


class DmxRx(Driver):
    """DMX512 receiver: a BREAK shows up as a zero frame with a low stop bit."""

    program = "dmx/rx.tas"

    def __init__(self, dev, eng, rx):
        super().__init__(dev, eng)
        dev.load(eng, self.program, BIT=dev.clocks(250_000))
        dev.configure(eng, **self.regs(rx))
        self._start()

    @staticmethod
    def regs(rx):
        return dict(pin=pincfg(in_base=rx), shift=shiftcfg(in_right=1))

    @staticmethod
    def packets(words):
        """[(start_code, slots, framing_errors)] from received words. A frame whose first
        stop bit is low starts a packet: a BREAK, or the tail of one seen mid-frame."""
        out = []
        for w in words:
            if not (w >> 8) & 1:                       # low stop bit: BREAK (as in any
                out.append([None, bytearray(), 0])     # UART-based DMX receiver)
            elif out:
                if out[-1][0] is None:
                    out[-1][0] = w & 0xFF
                else:
                    out[-1][1].append(w & 0xFF)
                out[-1][2] += 0 if (w >> 8) & 1 else 1
        return [(sc, bytes(sl), err) for sc, sl, err in out]

    def receive(self, nslots):
        return self.packets(self.dev.drain(self.eng, nslots + 2))[-1]


class OneWire(Commands):
    """1-Wire host, standard speed: reset/presence, byte writes and reads, CRC-8/MAXIM of the
    bytes read computed by the engine's CRC unit."""

    RESET, WRITE, READ, CRC = 0, 1, 2, 3
    program = "onewire/host.tas"

    def __init__(self, dev, eng, dq):
        super().__init__(dev, eng)
        dev.load(eng, self.program, US=round(dev.clock_hz / 1e6))
        dev.configure(eng, **self.regs(dq))
        self._start()

    @staticmethod
    def regs(dq):
        c = crc_regs("CRC-8/MAXIM-DOW")
        return dict(pin=pincfg(out_base=dq, out_count=1, set_base=dq, set_count=1, in_base=dq),
                    shift=shiftcfg(in_right=1, out_right=1), mask=1 << dq, od=1 << dq,
                    cpoly=c["cpoly"], cinit=c["cinit"], ccfg=c["ccfg"], cxor=c["cxor"])

    @classmethod
    def commands(cls, write=b"", read=0, reset=True, crc=False):
        cmds = [(cls.RESET, 1)] if reset else []
        cmds += [(cls.WRITE | (b & 0xFF) << 8, 0) for b in bytes(write)]
        cmds += [(cls.READ, 1)] * read
        if crc:
            cmds.append((cls.CRC, 1))
        return cmds

    def transaction(self, write=b"", read=0, crc=False):
        """Reset, write, read. Returns (presence, bytes read, CRC of them or None)."""
        res = self._run(self.commands(write, read, crc=crc))
        presence = (res[0] & 1) == 0
        data = bytes(w & 0xFF for w in res[1:1 + read])
        return presence, data, (res[-1] & 0xFF) if crc else None

    def read_rom(self):
        """(presence, 8 ROM bytes, CRC intact)."""
        p, rom, c = self.transaction(b"\x33", 8, crc=True)
        return p, rom, c == 0

    def read_scratchpad(self):
        """SKIP ROM, READ SCRATCHPAD: (presence, 9 bytes, CRC intact)."""
        p, sp, c = self.transaction(b"\xcc\xbe", 9, crc=True)
        return p, sp, c == 0


class Dali(Commands):
    """DALI control device (IEC 62386-101, logic level): Manchester forward frames from the
    line coder, backward frames through the line decoder with clock recovery, same table.
    `time_scale` > 1 runs every duration that many times faster (used in RTL simulation)."""

    program = "dali/ctrl.tas"
    NO_ANSWER = 0x200

    def __init__(self, dev, eng, tx, rx, time_scale=1, window_te=30):
        super().__init__(dev, eng)
        self.te = round(dev.clock_hz / 2400 / time_scale)
        dev.load(eng, self.program, TE=self.te, TMO=max(1, window_te * self.te // 66))
        dev.configure(eng, **self.regs(tx, rx, self.te))
        self._start()

    @staticmethod
    def regs(tx, rx, te):
        return dict(pin=pincfg(set_base=tx, set_count=1, jmp_pin=26),
                    shift=shiftcfg(in_right=0, out_right=0),
                    lc=lccfg("manchester", tx, idle=1), lcdiv=te | rxcfg(rx, eof_n=4),
                    mask=1 << tx)

    @staticmethod
    def word(addr_byte, data_byte, answer):
        return 1 << 31 | ((addr_byte & 0xFF) << 8 | (data_byte & 0xFF)) << 15 | int(answer) << 14

    @classmethod
    def answer(cls, w):
        """Backward frame byte, None for no answer; raises on a malformed frame."""
        if w == cls.NO_ANSWER:
            return None
        if (w >> 8) & 1 != 1 or w >> 9:
            raise TesseraError(f"DALI backward frame malformed: {w:#x}")
        return w & 0xFF

    def send(self, addr_byte, data_byte, answer=False):
        while self.dev.status(self.eng)["tx_count"] >= 2:
            self.dev.wait(self.te)
        self.dev.push(self.eng, self.word(addr_byte, data_byte, answer))
        if not answer:
            return None
        # a forward frame, the answer window and a backward frame last ~100 TE
        return self.answer(self.dev.drain(self.eng, 1, tries=max(1000, self.te // 3))[0])

    def dapc(self, short, level):
        """Direct arc power control: short address 0-63, or None for broadcast."""
        self.send(0xFE if short is None else short << 1, level)

    def command(self, short, cmd):
        self.send(0xFF if short is None else short << 1 | 1, cmd)

    def query(self, short, cmd):
        return self.send(0xFF if short is None else short << 1 | 1, cmd, answer=True)


def _nec_timing(clock_hz, carrier_hz, time_scale):
    clk = clock_hz / time_scale
    c = round(clk / (2 * carrier_hz))
    u = clk * 562.5e-6
    nb, nl = round(u / (2 * c)), round(16 * u / (2 * c))
    burst = nb * 2 * c
    ls = round(24 * u) - nl * 2 * c
    lsq = ls // 5
    s1 = round(4 * u) - burst
    return dict(C=c, NB=nb, NL=nl, LS1=ls - 4 * lsq, LSQ=lsq, S0=round(2 * u) - burst,
                S1A=s1 // 2, S1B=s1 - s1 // 2)


class NecTx(Driver):
    """NEC infrared remote transmitter: the engine makes the 38 kHz carrier and the pulse
    distance coding on its absolute time grid. Drive an IR LED (through a transistor)."""

    program = "ir/nec_tx.tas"

    def __init__(self, dev, eng, pin, carrier_hz=38_000, time_scale=1):
        super().__init__(dev, eng)
        self.timing = _nec_timing(dev.clock_hz, carrier_hz, time_scale)
        dev.load(eng, self.program, **self.timing)
        dev.configure(eng, **self.regs(pin))
        self._start()

    @staticmethod
    def regs(pin):
        return dict(pin=pincfg(set_base=pin, set_count=1), shift=shiftcfg(out_right=1),
                    mask=1 << pin)

    @staticmethod
    def code(addr, cmd):
        return (addr & 0xFF) | (~addr & 0xFF) << 8 | (cmd & 0xFF) << 16 | (~cmd & 0xFF) << 24

    def send(self, addr, cmd):
        self.dev.push(self.eng, self.code(addr, cmd))


class NecRx(Driver):
    """NEC infrared receiver behind a demodulating IR receiver module (active low)."""

    program = "ir/nec_rx.tas"
    REPEAT = 0xFFFFFFFF

    def __init__(self, dev, eng, pin, time_scale=1):
        super().__init__(dev, eng)
        self.time_scale = time_scale
        dev.load(eng, self.program, **self.defines(dev.clock_hz, time_scale))
        dev.configure(eng, **self.regs(pin))
        self._start()

    @staticmethod
    def defines(clock_hz, time_scale=1):
        clk = clock_hz / time_scale
        return dict(Q8=round(clk * 1e-3), Q25=round(clk * 2.5e-3 / 3), S=round(clk * 0.85e-3))

    @staticmethod
    def regs(pin):
        return dict(pin=pincfg(in_base=pin, jmp_pin=pin), shift=shiftcfg(in_right=1))

    @classmethod
    def decode(cls, w):
        """("repeat",) or (address, command, inverted copies correct)."""
        if w == cls.REPEAT:
            return ("repeat",)
        a, na, c, nc = w & 0xFF, (w >> 8) & 0xFF, (w >> 16) & 0xFF, w >> 24
        return (a, c, a ^ na == 0xFF and c ^ nc == 0xFF)

    def receive(self, n=1, timeout_ms=150):
        """n frames or repeat codes, waiting up to timeout_ms (at full time scale) for each."""
        tries = n * round(self.dev.clock_hz / self.time_scale * timeout_ms / 1000) // 1000 + 200
        return [self.decode(w) for w in self.dev.drain(self.eng, n, tries=tries)]


__all__ = ["UartTx", "UartRx", "SpiHost", "I2cHost", "I2cBus", "SpiTarget", "JtagHost", "SwdHost", "Ps2Device", "Ps2Host", "CanTx", "CanRx", "UsbTx", "UsbRx", "UsbDevice", "EthTx", "EthRx", "IpEcho", "Crc", "LineTx", "LineRx", "Ws2812", "DmxTx", "DmxRx", "OneWire", "Dali",
           "NecTx", "NecRx"]


# ---------------- added 21 Dec 2026 (firmware only): MIDI, LIN, Modbus RTU, SMBus, I2S, MDIO,
# ---------------- Wiegand, DHT22. No change to the Verilog.

def exchange(dev, tx_eng, words, rx_eng, done, limit=20000):
    """Push `words` to one engine while collecting words from another (or the same one),
    until done(collected) is true. Neither FIFO can block the other."""
    words, got = list(words), []
    for _ in range(limit):
        if not words and done(got):
            return got
        if dev.status(rx_eng)["rx_count"]:
            got.append(dev.pop(rx_eng))
        elif words and dev.status(tx_eng)["tx_count"] < 2:
            dev.push(tx_eng, words.pop(0))
    raise TesseraError("no answer on the wire")


def midi_messages(data):
    """Split a MIDI byte stream into messages (tuples starting with the status byte). Handles
    running status, real-time bytes in the middle of a message, and system exclusive."""
    length = {0x8: 2, 0x9: 2, 0xA: 2, 0xB: 2, 0xC: 1, 0xD: 1, 0xE: 2}
    out, status, buf, sysex = [], None, [], None
    for b in bytes(data):
        if b >= 0xF8:                                   # real time: one byte, anywhere
            out.append((b,))
        elif b == 0xF0:
            sysex, status = [b], None
        elif b == 0xF7 and sysex is not None:
            out.append(tuple(sysex + [b]))
            sysex = None
        elif sysex is not None and b < 0x80:
            sysex.append(b)
        elif b & 0x80:
            status, buf, sysex = b, [], None
        elif status is not None and status < 0xF0:
            buf.append(b)
            if len(buf) == length[status >> 4]:
                out.append((status, *buf))
                buf = []                                # running status: the status stays
    return out


class MidiOut(UartTx):
    """MIDI out: a UART at 31,250 baud (1,920 clocks per bit at 60 MHz, exact), 8N1."""

    BAUD = 31250

    def __init__(self, dev, eng, tx):
        super().__init__(dev, eng, tx, baud=self.BAUD)

    def note_on(self, channel, note, velocity=64):
        self.write([0x90 | channel, note, velocity])

    def note_off(self, channel, note, velocity=0):
        self.write([0x80 | channel, note, velocity])

    def control(self, channel, controller, value):
        self.write([0xB0 | channel, controller, value])


class MidiIn(UartRx):
    """MIDI in: the UART receiver at 31,250 baud; `messages` splits the bytes."""

    def __init__(self, dev, eng, rx):
        super().__init__(dev, eng, rx, baud=MidiOut.BAUD)

    def messages(self, nbytes):
        return midi_messages(self.read(nbytes))


def lin_pid(ident):
    """LIN protected identifier: the 6-bit ID with its two parity bits."""
    p0 = (ident ^ ident >> 1 ^ ident >> 2 ^ ident >> 4) & 1
    p1 = ~(ident >> 1 ^ ident >> 3 ^ ident >> 4 ^ ident >> 5) & 1
    return (ident & 0x3F) | p0 << 6 | p1 << 7


def lin_checksum(data, pid=None):
    """LIN checksum over the data (classic) or the protected ID and the data (enhanced)."""
    total = sum(bytes(data)) + (0 if pid is None else pid)
    while total > 0xFF:
        total = (total & 0xFF) + (total >> 8)
    return 0xFF ^ total


class LinMaster(Driver):
    """LIN master. One engine sends the header (break, sync, protected ID) and, for frames the
    master publishes, the data and checksum. A second engine listens on the bus through the
    transceiver's RXD, so the master also hears what the slaves answer. TXD and RXD are
    separate pins, as on every LIN transceiver."""

    program, rx_program = "lin/master.tas", "dmx/rx.tas"    # the receiver reports the stop bit

    def __init__(self, dev, eng, rx_eng, txd, rxd, baud=19200, break_bits=13, enhanced=True):
        super().__init__(dev, eng)
        self.rx = Driver(dev, rx_eng)
        self.enhanced = enhanced
        dev.load(eng, self.program, **self.defines(dev.clocks(baud), break_bits))
        dev.configure(eng, **self.regs(txd))
        dev.load(rx_eng, self.rx_program, BIT=dev.clocks(baud))
        dev.configure(rx_eng, **self.rx_regs(rxd))
        self.rx._start()
        self._start()

    @staticmethod
    def defines(bit, break_bits=13):
        return dict(BIT=bit, BRK=break_bits * bit, DEL=bit)

    @staticmethod
    def regs(txd):
        return dict(pin=pincfg(out_base=txd, out_count=1, set_base=txd, set_count=1),
                    shift=shiftcfg(out_right=1), mask=1 << txd)

    @staticmethod
    def rx_regs(rxd):
        return dict(pin=pincfg(in_base=rxd), shift=shiftcfg(in_right=1))

    @staticmethod
    def words(ident, data=None, enhanced=True):
        """Words for the sending engine: the header, plus data and checksum if given."""
        pid = lin_pid(ident)
        out = [0x100 | 0x55, pid]
        if data is not None:
            out += list(bytes(data)) + [lin_checksum(data, pid if enhanced else None)]
        return out

    @staticmethod
    def parse(rxwords, enhanced=True):
        """What the listening engine heard for one frame -> (id, data, checksum ok).
        Its first word is the break: a zero byte with a low stop bit."""
        ws = list(rxwords)
        if (ws[0] >> 8) & 1 or ws[1] & 0xFF != 0x55:
            raise TesseraError("LIN: no break and sync at the start of the frame")
        pid = ws[2] & 0xFF
        data, ck = bytes(w & 0xFF for w in ws[3:-1]), ws[-1] & 0xFF
        return pid & 0x3F, data, ck == lin_checksum(data, pid if enhanced else None)

    def _frame(self, words, ndata):
        got = exchange(self.dev, self.eng, words, self.rx.eng, lambda g: len(g) >= ndata + 4)
        return self.parse(got, self.enhanced)

    def publish(self, ident, data):
        """Send a whole frame. Returns it as heard back on the bus."""
        return self._frame(self.words(ident, data, self.enhanced), len(data))

    def subscribe(self, ident, ndata):
        """Send a header and collect a slave's answer of `ndata` bytes."""
        return self._frame(self.words(ident), ndata)


class Modbus(Driver):
    """Modbus RTU client (master), 8N2. The sending engine computes the CRC-16 as the bytes go
    out, appends it and keeps 3.5 character times of silence. The receiving engine pushes each
    byte, runs it through the CRC unit and reports the end of the frame with the CRC verdict.
    Use an RS-485 transceiver with automatic direction control, or drive DE from a GPIO."""

    program, rx_program = "modbus/tx.tas", "modbus/rx.tas"

    def __init__(self, dev, eng, rx_eng, tx, rx, baud=115200):
        super().__init__(dev, eng)
        self.rx = Driver(dev, rx_eng)
        d = self.defines(dev.clocks(baud))
        dev.load(eng, self.program, **d)
        dev.configure(eng, **self.regs(tx))
        dev.load(rx_eng, self.rx_program, **d)
        dev.configure(rx_eng, **self.rx_regs(rx))
        self.rx._start()
        self._start()

    @staticmethod
    def defines(bit):
        gap = round(3.5 * 11 * bit)
        if gap > 0xFFFF:
            raise ValueError("this program covers 3.5 characters up to 65,535 clocks")
        return dict(BIT=bit, GAP=gap)

    @staticmethod
    def _crc():
        c = crc_regs("CRC-16/MODBUS")
        return dict(cpoly=c["cpoly"], cinit=c["cinit"], ccfg=c["ccfg"], cxor=c["cxor"])

    @classmethod
    def regs(cls, tx):
        return dict(pin=pincfg(out_base=tx, out_count=1, set_base=tx, set_count=1),
                    shift=shiftcfg(out_right=1), mask=1 << tx, **cls._crc())

    @classmethod
    def rx_regs(cls, rx):
        return dict(pin=pincfg(in_base=rx, jmp_pin=rx), shift=shiftcfg(in_right=1, out_right=1),
                    **cls._crc())

    @staticmethod
    def words(frame):
        """Words for the sending engine: the bytes without CRC, the last one flagged."""
        frame = bytes(frame)
        return list(frame[:-1]) + [0x100 | frame[-1]]

    @staticmethod
    def parse(rxwords):
        """Receiver words -> (frame without its CRC bytes, CRC ok)."""
        body = bytes(w & 0xFF for w in rxwords[:-1])
        return body[:-2], rxwords[-1] == 0x100

    def request(self, frame):
        """Send a request (address, function, data: no CRC). Returns (answer, CRC ok)."""
        got = exchange(self.dev, self.eng, self.words(frame), self.rx.eng,
                       lambda g: bool(g) and g[-1] >= 0x100)
        return self.parse(got)

    def read_holding(self, unit, first, count):
        ans, ok = self.request(bytes([unit, 3, first >> 8, first & 0xFF, count >> 8, count & 0xFF]))
        if not ok or len(ans) != 3 + 2 * count or ans[1] != 3:
            return None
        return [ans[3 + 2 * i] << 8 | ans[4 + 2 * i] for i in range(count)]

    def write_single(self, unit, reg, value):
        req = bytes([unit, 6, reg >> 8, reg & 0xFF, value >> 8, value & 0xFF])
        ans, ok = self.request(req)
        return ok and ans == req


class SmBus:
    """SMBus on the I2C program, with packet error checking (PEC). The PEC is a CRC-8 over
    every byte of the message; it is computed and checked by the CRC unit of a second
    engine, not in Python."""

    def __init__(self, dev, eng, crc_eng, sda, scl, hz=100_000):
        self.bus = I2cBus(dev, eng, sda, scl, hz=hz)
        self.crc = Crc(dev, crc_eng, "CRC-8/SMBUS")

    def write_byte_data(self, addr7, command, value):
        """Write Byte with PEC. True if every byte was acknowledged."""
        msg = [addr7 << 1, command, value]
        acks, _ = self.bus.transaction(addr7, write=bytes(msg[1:] + [self.crc.compute(msg)]))
        return all(acks)

    def read_data(self, addr7, command, nbytes=1):
        """Read Byte (1) or Read Word (2) with PEC: (data, PEC ok), or None if not acknowledged."""
        acks, data = self.bus.transaction(addr7, write=bytes([command]), read=nbytes + 1)
        if not all(acks):
            return None
        msg = [addr7 << 1, command, addr7 << 1 | 1] + list(data)
        return data[:nbytes], self.crc.compute(msg) == 0


class I2sTx(Driver):
    """I2S transmitter: BCLK and WS from the side-set pins (WS is the pin after BCLK), data
    MSB first, 32 bits per channel. BCLK = clock / (2 * half); sample rate = BCLK / 64.
    At 60 MHz, half = 10 gives 46,875 Hz (48 kHz exactly needs a 61.44 MHz clock)."""

    program = "i2s/tx.tas"

    def __init__(self, dev, eng, sd, bclk, half=10):
        super().__init__(dev, eng)
        self.sample_rate = dev.clock_hz / (2 * half) / 64
        dev.load(eng, self.program, HALF=half)
        dev.configure(eng, **self.regs(sd, bclk))
        self._start()

    @staticmethod
    def regs(sd, bclk):
        return dict(pin=pincfg(out_base=sd, out_count=1), side=sidecfg(base=bclk, bits=2),
                    shift=shiftcfg(out_right=0, autopull=1, pull_th=32),
                    mask=(1 << sd) | (3 << bclk))

    def write(self, frames):
        """frames: (left, right) pairs of 32-bit words."""
        self.dev.push_all(self.eng, [w & 0xFFFFFFFF for frame in frames for w in frame])


class Mdio(Driver):
    """MDIO station (IEEE 802.3 clause 22): reads and writes the registers of Ethernet PHYs.
    MDC at clock / (2 * half): 1.875 MHz at 60 MHz with half = 16 (the limit is 2.5 MHz)."""

    program = "mdio/host.tas"

    def __init__(self, dev, eng, mdc, mdio, half=16):
        super().__init__(dev, eng)
        dev.load(eng, self.program, HALF=half)
        dev.configure(eng, **self.regs(mdc, mdio))
        self._start()

    @staticmethod
    def regs(mdc, mdio):
        return dict(pin=pincfg(out_base=mdio, out_count=1, set_base=mdio, set_count=1,
                               in_base=mdio),
                    side=sidecfg(base=mdc, bits=1),
                    shift=shiftcfg(in_right=0, out_right=0, autopush=1, autopull=1,
                                   push_th=8, pull_th=8),
                    mask=(1 << mdio) | (1 << mdc), od=1 << mdio)

    @staticmethod
    def frame(phy, reg, value=None):
        """The 8 bytes of a frame: a read if `value` is None (ones from the turnaround on)."""
        if value is None:
            head, value = 0b0110 << 12 | phy << 7 | reg << 2 | 0b11, 0xFFFF
        else:
            head = 0b0101 << 12 | phy << 7 | reg << 2 | 0b10
        return bytes([0xFF] * 4 + [head >> 8, head & 0xFF, value >> 8, value & 0xFF])

    def _xfer(self, data):
        out = []
        for b in data:
            self.dev.push(self.eng, b << 24)
            out.append(self.dev.drain(self.eng, 1)[0] & 0xFF)
        return out

    def read(self, phy, reg):
        """Register value, or None if no PHY drove the turnaround bit low."""
        got = self._xfer(self.frame(phy, reg))
        return None if got[5] & 1 else got[6] << 8 | got[7]

    def write(self, phy, reg, value):
        self._xfer(self.frame(phy, reg, value))


def wiegand26(facility, card):
    """The 26-bit Wiegand code: even parity, 8-bit facility code, 16-bit card number, odd parity."""
    body = (facility & 0xFF) << 16 | (card & 0xFFFF)
    even = bin(body >> 12).count("1") & 1               # over the first 12 data bits
    odd = 1 - (bin(body & 0xFFF).count("1") & 1)        # over the last 12
    return even << 25 | body << 1 | odd


class WiegandTx(Driver):
    """Wiegand output, as a card reader sends it: a 50 us low pulse on D0 for a 0 or on D1 (the
    pin after D0) for a 1, one bit every millisecond. `scale` divides the times (tests only)."""

    program = "wiegand/tx.tas"

    def __init__(self, dev, eng, d0, bits=26, scale=1):
        super().__init__(dev, eng)
        self.bits = bits
        dev.load(eng, self.program, **self.defines(dev.clock_hz, bits, scale))
        dev.configure(eng, **self.regs(d0))
        self._start()

    @staticmethod
    def defines(clock_hz, bits=26, scale=1):
        us = clock_hz / 1e6 / scale
        return dict(BITS=bits, PULSE=round(50 * us), GAP=round(950 * us))

    @staticmethod
    def regs(d0):
        return dict(pin=pincfg(set_base=d0, set_count=2), shift=shiftcfg(out_right=0),
                    mask=3 << d0)

    def send(self, code):
        self.dev.push(self.eng, (code << (32 - self.bits)) & 0xFFFFFFFF)


class Dht22(Driver):
    """DHT22 / AM2302 temperature and humidity sensor on one open-drain pin with a pull-up.
    `scale` divides the times (tests only)."""

    program = "dht/host.tas"

    def __init__(self, dev, eng, data, scale=1):
        super().__init__(dev, eng)
        dev.load(eng, self.program, **self.defines(dev.clock_hz, scale))
        dev.configure(eng, **self.regs(data))
        self._start()

    @staticmethod
    def defines(clock_hz, scale=1):
        us = clock_hz / 1e6 / scale
        return dict(START=round(1000 * us), TH=round(48 * us))

    @staticmethod
    def regs(data):
        return dict(pin=pincfg(set_base=data, set_count=1, in_base=data),
                    shift=shiftcfg(in_right=0), mask=1 << data, od=1 << data)

    @staticmethod
    def parse(words):
        """(humidity in %, temperature in degrees C, checksum ok) from the two result words."""
        raw, ck = words[0], words[1] & 0xFF
        b = [(raw >> s) & 0xFF for s in (24, 16, 8, 0)]
        t = ((b[2] & 0x7F) << 8 | b[3]) / 10
        return (b[0] << 8 | b[1]) / 10, -t if b[2] & 0x80 else t, sum(b) & 0xFF == ck

    def read(self):
        self.dev.push(self.eng, 0)
        return self.parse(self.dev.drain(self.eng, 2))


class EdgeCapture(Driver):
    """Stamp every edge on a pin with the chip's clock counter. With tessera.identify this
    names an unknown line code and finds its table. `idle` is the line's level at rest."""

    program = "capture/edges.tas"

    def __init__(self, dev, eng, pin, idle=0):
        super().__init__(dev, eng)
        self.first_level = 1 - idle
        dev.load(eng, self.program, FIRST=self.first_level)
        dev.configure(eng, **self.regs(pin))
        self._start()

    @staticmethod
    def regs(pin):
        return dict(pin=pincfg(in_base=pin), side=sidecfg(edge_pin=pin))

    def read(self, quiet=30):
        """Edge times, until none arrives for about 2 * `quiet` host frames. Each word takes
        one host frame, so edges may come about every 350 clocks on average on one lane."""
        out = []
        while True:
            try:
                out += self.dev.drain(self.eng, 1, tries=quiet)
            except TesseraError:
                return out


class EdgeBurst(Driver):
    """Stamp `n` edges into the engine's memory, then read them: for signals faster than the host link."""

    program = "capture/burst.tas"

    def __init__(self, dev, eng, pin, idle=0, n=192):
        super().__init__(dev, eng)
        if n % 2 or not 2 <= n <= 224:
            raise ValueError("n must be even, 2 to 224")
        self.first_level, self.n = 1 - idle, n
        dev.load(eng, self.program, FIRST=self.first_level, N=n)
        dev.configure(eng, **EdgeCapture.regs(pin))
        self._start()

    def read(self, tries=100_000):
        return self.dev.drain(self.eng, self.n, tries=tries)


class LineListener(Driver):
    """Hear whole frames in the line code `code` (a result of tessera.identify). `read` gives lists of bits. The
    first frame is thrown away: it may have begun before the chip listened."""

    program = "line/listen.tas"

    def __init__(self, dev, eng, pin, code, quiet_chips=12):
        super().__init__(dev, eng)
        chip = round(code["period"])
        dev.load(eng, self.program, WAIT=min(65535, max(1, quiet_chips * chip // 4)))
        dev.configure(eng, pin=pincfg(jmp_pin=27), shift=shiftcfg(in_right=1), lcdiv=LineHands.receiver(code, pin),
                      lc=lccfg((code["table"], code["k"], code["toggle"]), 31, idle=code["idle"]))
        self._start()
        self.fresh = True

    def read(self, tries=100_000):
        """The bits of the next frame, oldest first (the first 32 if there are more)."""
        if self.fresh:
            self.dev.drain(self.eng, 2, tries=tries)
            self.fresh = False
        n, v = self.dev.drain(self.eng, 2, tries=tries)
        return [v >> i & 1 for i in range(32 - min(n, 32), 32)]


# ---------------- added 22 Dec 2026: programs that need the data memory and links of ISA v1

class I2cEeprom(Driver):
    """The chip as an I2C EEPROM (24C02 style, 256 bytes) on its own: after `__init__` no host
    access is needed. The contents are the engine's memory words 128-191."""

    program = "emulate/i2c_eeprom.tas"
    DATA_WORD = 128

    def __init__(self, dev, eng, sda, addr=0x50, contents=b""):
        super().__init__(dev, eng)
        self.dev.load(eng, self.program, ADDR=addr)
        dev.load_data(eng, self.DATA_WORD, bytes(contents).ljust(256, b"\xff"))
        dev.configure(eng, **self.regs(sda))
        self._start()

    @staticmethod
    def regs(sda):
        """SDA on pin `sda`, SCL on the next pin."""
        return dict(pin=pincfg(out_base=sda, out_count=1, set_base=sda, set_count=1, in_base=sda,
                               jmp_pin=sda + 1),
                    shift=shiftcfg(in_right=0, out_right=0), mask=1 << sda, od=1 << sda)


class SpiFlash(Driver):
    """The chip as a small SPI NOR flash (mode 0; commands 0x9F and 0x03) on its own. Contents:
    768 bytes at addresses 256-1023."""

    program = "emulate/spi_flash.tas"
    BASE = 256

    def __init__(self, dev, eng, mosi, miso, cs, jedec=(0xEF, 0x40, 0x10), contents=b""):
        """SCK is the pin after MOSI."""
        super().__init__(dev, eng)
        dev.load(eng, self.program, CS=cs)
        dev.load_data(eng, 63, bytes(jedec) + b"\0")
        dev.load_data(eng, self.BASE // 4, bytes(contents).ljust(768, b"\xff"))
        dev.configure(eng, **self.regs(mosi, miso, cs))
        self._start()

    @staticmethod
    def regs(mosi, miso, cs):
        return dict(pin=pincfg(out_base=miso, out_count=1, in_base=mosi, jmp_pin=cs),
                    shift=shiftcfg(in_right=0, out_right=0), mask=1 << miso)


class UsbDevice(Driver):
    """A USB low-speed device (1.5 Mbit/s) on its own: after `__init__` the chip enumerates and
    answers control requests from the engine's memory, with no host access. What the device is, is
    data: `requests` maps the first four SETUP bytes (bmRequestType, bRequest, wValue) to the bytes
    to answer (b"" = accept, nothing to send); every other request gets STALL. The default is a
    three-button HID mouse. `pin` is D-, the next pin D+ (both bidirectional). Reports are words in
    the TX FIFO, from `report` or from another engine over a link. Logic levels: the board needs
    3.3 V signalling, series resistors and the 1.5 kohm pull-up on D-."""

    program = "usb/device_ls.tas"
    END = 245                   # the program's variables start here; the request table ends here
    TOK, PID1 = 249, 254

    MOUSE_REPORT = bytes.fromhex(           # three buttons, 5 bits of padding, X and Y (relative)
        "05010902a10105091901290315002501950375018102950175058103"
        "0501093009311581257f750895028106c0")

    @classmethod
    def mouse(cls, vid=0x1209, pid=0x0001, product="Tessera"):
        """Requests of a HID boot mouse. 1209:0001 is the pid.codes number for private testing."""
        def le(v):
            return v.to_bytes(2, "little")
        rep = cls.MOUSE_REPORT
        device = bytes([18, 1, 0x10, 0x01, 0, 0, 0, 8]) + le(vid) + le(pid) + le(0x0100) + bytes([0, 1, 0, 1])
        config = (bytes([9, 2, 34, 0, 1, 1, 0, 0x80, 50])               # 1 interface, bus powered, 100 mA
                  + bytes([9, 4, 0, 0, 1, 3, 1, 2, 0])                  # HID, boot, mouse
                  + bytes([9, 0x21, 0x11, 0x01, 0, 1, 0x22]) + le(len(rep))
                  + bytes([7, 5, 0x81, 3, 3, 0, 10]))                   # endpoint 1 IN, 3 bytes, 10 ms
        name = product.encode("utf-16-le")
        return {(0x80, 6, 0x0100): device, (0x80, 6, 0x0200): config,
                (0x80, 6, 0x0300): bytes([4, 3, 0x09, 0x04]),           # US English
                (0x80, 6, 0x0301): bytes([2 + len(name), 3]) + name,
                (0x81, 6, 0x2200): rep, (0x00, 9, 1): b"", (0x21, 10, 0): b""}

    def __init__(self, dev, eng, pin, requests=None):
        super().__init__(dev, eng)
        bit = dev.clocks(1_500_000)
        requests = self.mouse() if requests is None else requests
        tab = self.END - 2 * len(requests)
        n = len(dev.load(eng, self.program, BIT=bit, TAB=tab))
        for word, data in self.image(requests, n):
            dev.load_data(eng, word, data)
        dev.configure(eng, **self.regs(pin, bit))
        self._start()

    @classmethod
    def image(cls, requests, first):
        """What goes into the engine's memory after the program (`first` words): [(word, bytes)]."""
        tab = cls.END - 2 * len(requests)
        blob, table = b"", b""
        for (rtype, req, value), data in requests.items():
            table += bytes([rtype, req]) + value.to_bytes(2, "little")
            table += (first * 4 + len(blob) | len(data) << 16).to_bytes(4, "little")
            blob += data
        if first * 4 + len(blob) > tab * 4:
            raise TesseraError(f"the descriptors need {len(blob)} bytes; {(tab - first) * 4} are free")
        from ..decode import lsb_bits, usb_crc_bits
        zero = [0] * 11
        token = sum(b << i for i, b in enumerate(zero + usb_crc_bits(zero, 5)))
        var = [0] * (256 - cls.END)
        var[cls.TOK - cls.END], var[cls.PID1 - cls.END] = token, 0xC380
        return [(first, blob), (tab, table + b"".join(v.to_bytes(4, "little") for v in var))]

    @staticmethod
    def regs(pin, bit):
        return dict(pin=pincfg(set_base=pin, set_count=2, in_base=pin),
                    shift=shiftcfg(in_right=0, out_right=1), mask=3 << pin,
                    lc=lccfg("nrzi", pin, idle=1, diff=1, stuff_n=6, stuff_mode=0),
                    lcdiv=bit | rxcfg(pin, eof_n=0),
                    cpoly=0x8005, cinit=0xFFFF, ccfg=0x2F, cxor=0xFFFF)

    @staticmethod
    def report_word(buttons=0, dx=0, dy=0):
        return 1 << 24 | (dy & 0xFF) << 16 | (dx & 0xFF) << 8 | buttons & 7

    def report(self, buttons=0, dx=0, dy=0):
        self.dev.push(self.eng, self.report_word(buttons, dx, dy))

    @classmethod
    def play(cls, dev, eng, to, moves):
        """Engine `eng` plays (buttons, dx, dy) moves from its memory, over and over, into the USB
        engine `to`: the mouse moves with no host computer. The PC's polling sets the pace."""
        dev.load(eng, "standalone/player.tas", COUNT=len(moves), SCRIPT=64, PERIOD=1)
        dev.load_data(eng, 64, b"".join(cls.report_word(*m).to_bytes(4, "little") for m in moves))
        dev.link({eng: to})
        Driver(dev, eng)._start()


class IpEcho(Driver):
    """A 10BASE-T station on its own: after `__init__` one engine answers ARP requests, ping and
    UDP echo (port 7) for its address and sends the link pulses, with no host access. Frames up
    to MAX bytes (FCS included). `tx` is TD+, the next pin TD-; `rx` is RD (high = positive).
    Logic level: a real link needs a line driver, a receiver and magnetics.
    rest_high=True: the receiver's output is high while the line is quiet (an RS-485 receiver such
    as the MAX3485), so a frame's first edge starts its first bit instead of falling in the middle."""

    program = "eth/ip_echo.tas"
    MAX = 296
    DATA, BUF = 152, 181

    def __init__(self, dev, eng, tx, rx, mac, ip, nlp_interval=960_000, rest_high=False):
        super().__init__(dev, eng)
        dev.load(eng, self.program, DATA=self.DATA, BUF=self.BUF, MAX=self.MAX)
        dev.load_data(eng, self.DATA, self.image(tx, rx, mac, ip, nlp_interval))
        dev.configure(eng, **self.regs(tx, rx, rest_high))
        self._start()

    @staticmethod
    def _pins(tx, rx, jmp):
        return pincfg(set_base=tx, set_count=2, in_base=rx, jmp_pin=jmp)

    @classmethod
    def image(cls, tx, rx, mac, ip, nlp_interval=960_000):
        """The words after the program: constants, variables and the two lists of pieces."""
        mac, ip = bytes(mac), bytes(ip)
        assert len(mac) == 6 and len(ip) == 4
        f, me = cls.BUF * 4 + 2, cls.DATA * 4 + 2

        def piece(at, n):
            return at | (n - 1) << 16
        # ARP reply: to the asker, from us; the fixed fields; "reply" (the bytes 0, 2 in the last
        # word); our addresses; the asker's; the padding as it came
        oper = (cls.DATA + 28) * 4
        arp = [piece(f + 6, 6), piece(me, 6), piece(f + 12, 8), piece(oper, 2), piece(me, 6),
               piece(f + 38, 4), piece(f + 22, 10), piece(f + 42, 18), 0]
        ipl = [piece(f + 6, 6), piece(me, 6), piece(f + 12, 14), piece(f + 30, 4), piece(f + 26, 4),
               0, 0]                         # LAST, written for every frame; end of the list
        words = [int.from_bytes(b"\0\0" + mac[:2], "little"), int.from_bytes(mac[2:], "little"),
                 int.from_bytes(ip, "little"), 0x55555555, 0xD5555555, EthRx.RESIDUE,
                 int.from_bytes(bytes([6, 4, 0, 1]), "little"), nlp_interval,
                 cls._pins(tx, rx, 27), cls._pins(tx, rx, 24), 0, 0] + arp + ipl + [0x0200]
        assert len(words) == cls.BUF - cls.DATA
        words.append(0)                      # the two bytes before a frame: compared as 0, 0, and
                                             # memory powers up random
        return b"".join(w.to_bytes(4, "little") for w in words)

    @classmethod
    def regs(cls, tx, rx, rest_high=False):
        c = crc_regs("CRC-32/ISO-HDLC")
        return dict(pin=cls._pins(tx, rx, 27), shift=shiftcfg(in_right=0, out_right=1),
                    lc=lccfg("manchester", tx, idle=0, diff=1),
                    lcdiv=3 | rxcfg(rx, align=int(not rest_high), eof_n=4), mask=3 << tx,
                    cpoly=c["cpoly"], cinit=c["cinit"], ccfg=c["ccfg"], cxor=c["cxor"])


class AutoRateRx(Driver):
    """Receive a line code at a bit rate nobody gave: the engine times the preamble and writes
    its own LC_DIV. `per`: chips from one rising preamble edge to the next (2, 4 or 8).
    receive(n) returns (clocks per chip, words)."""

    program = "line/autorate_rx.tas"

    def __init__(self, dev, eng, pin, code="manchester", per=2, align=1, eof_n=3, idle=0):
        super().__init__(dev, eng)
        dev.load(eng, self.program, **self.defines(pin, per, align, eof_n))
        dev.configure(eng, **self.regs(pin, code, idle))
        self._start()

    @staticmethod
    def defines(pin, per, align, eof_n):
        return dict(PER=per, LOG=(8 * per).bit_length() - 1, RXCFG=rxcfg(pin, align=align, eof_n=eof_n))

    @staticmethod
    def regs(pin, code, idle=0):
        return dict(pin=pincfg(in_base=pin), side=sidecfg(edge_pin=pin), shift=shiftcfg(in_right=1),
                    lc=lccfg(code, 31, idle=idle))

    def receive(self, nwords):
        got = self.dev.drain(self.eng, nwords + 1)
        return got[0], got[1:]


class BugHunter:
    """Finds a bug in a real I2C memory and shrinks it to the fewest steps, inside the chip.

    Engine `mind` runs debug/hunt_i2c.tas: random traffic, its own copy of what the memory should
    hold, and the shrinking. Engine `hands` runs i2c/host.tas unchanged. The LINK register joins
    them. After `__init__` the host has nothing to do until `found()`.

    The memory under test must be readable and writable at addresses 0-15 (they are overwritten).
    `page` is its write page (256 = no page limit), `poll` how often to ask again while it is busy
    writing (0 for RAM and FRAM; an EEPROM needs its write time divided by about 10 SCL clocks).
    Pins: `sda`, SCL on the next one, `trigger` rises at the wrong byte."""

    program = "debug/hunt_i2c.tas"
    REPORT_WORD = 216
    FOUND, REPORT = 1, 2                            # event lines 0 and 1

    def __init__(self, dev, sda, trigger, addr7=0x50, page=256, steps=28, poll=0, seed=1, hz=400_000,
                 mind=0, hands=1):
        if not 1 <= steps <= 28:
            raise ValueError("1 to 28 steps per case")
        self.dev, self.mind, self.hands, self.n = dev, mind, hands, 4 + steps
        self.routes = {mind: hands, hands: mind}
        dev.load(hands, I2cBus.program, H=dev.clocks(2 * hz))
        dev.configure(hands, **I2cBus.regs(sda, sda + 1))
        dev.load(mind, self.program, DEV=addr7, PAGE=page, N=self.n, POLL=poll)
        dev.load_data(mind, self.REPORT_WORD, bytes(4 * 8) + self.reset_steps())
        dev.configure(mind, **self.regs(trigger, seed))
        dev.events(0)
        dev.link(self.routes)
        both = 1 << mind | 1 << hands
        dev.start(dev.enabled | both, both, both)

    @staticmethod
    def regs(trigger, seed):
        return dict(pin=pincfg(set_base=trigger, set_count=1), shift=shiftcfg(in_right=1, out_right=1),
                    mask=1 << trigger, cpoly=0x04C11DB7, cinit=seed or 1, ccfg=31, cxor=0)

    @staticmethod
    def reset_steps():
        """Four 4-byte writes that put addresses 0-15 in a known state."""
        return b"".join((3 << 28 | a << 24 | (0xA1B2C3 + 0x111111 * a & 0xFFFFFF)).to_bytes(4, "little")
                        for a in (0, 4, 8, 12))

    def found(self):
        return bool(self.dev.events_now() & self.FOUND)

    def report(self):
        """The shrunk case. The chip then repeats it for ever, so a scope can trigger on it."""
        self.dev.link({})
        self.dev.events(self.FOUND | self.REPORT)
        w = self.dev.drain(self.mind, 256 - self.REPORT_WORD)
        cases, runs, want, got = w[:4]
        steps = [self.step(v) for v in w[8:8 + self.n] if v]
        self.dev.link(self.routes)
        self.dev.events(self.FOUND)
        return dict(cases=cases, replays=runs, want=want, got=None if got == 256 else got,
                    steps=steps[4:], reset=steps[:4])

    @staticmethod
    def step(w):
        """A step word as ("write", address, bytes), ("read", address, count) or ("read on", count)."""
        kind, n, a = w >> 30, (w >> 28 & 3) + 1, w >> 24 & 15
        if kind < 2:
            return "write", a, w.to_bytes(4, "little")[:n]
        return ("read", a, n) if kind == 2 else ("read on", n)


class StandaloneLogger:
    """All three engines, no host: engine 2 plays an I2C read from its memory every `period_ms`,
    engine 0 runs it on the bus, engine 1 prints the bytes as hex text on a UART. The LINK
    register carries engine 2 -> engine 0 -> engine 1. After `__init__` the host can go away."""

    def __init__(self, dev, sda, scl, tx, addr7, reg, nbytes, baud=115200, hz=400_000, period_ms=100):
        cmds = [w for w, _ in I2cBus.commands(addr7, write=bytes([reg]), read=nbytes)]
        ms = dev.clock_hz / 1000
        bus, log, play = Driver(dev, 0), Driver(dev, 1), Driver(dev, 2)
        dev.load(0, I2cBus.program, H=dev.clocks(2 * hz))
        dev.configure(0, **I2cBus.regs(sda, scl))
        dev.load(1, "standalone/hexlog.tas", BIT=dev.clocks(baud), SKIP=3, COUNT=nbytes)
        dev.configure(1, **DmxTx.regs(tx))
        dev.load(2, "standalone/player.tas", COUNT=len(cmds), SCRIPT=64,
                 PERIOD=max(1, round(period_ms * ms / 65536)))
        dev.load_data(2, 64, b"".join(w.to_bytes(4, "little") for w in cmds))
        dev.link({2: 0, 0: 1})
        for d in (log, bus, play):
            d._start()


from .drawn import (Ac97Controller, AudTrace, CecInitiator, IecController, Microwire, MorseKeyer,  # noqa: E402,F401
                    SpdifTone, UsbPd, UsbPdPort)
from .twin import LineHands, SpiHands, SpiRamModel, TwinHunter, UartHands, ask  # noqa: E402,F401
