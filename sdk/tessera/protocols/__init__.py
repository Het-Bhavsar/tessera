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
    """The chip as an SPI device (CPHA = 0: modes 0 and 2), MSB first, for an outside host on
    SCK <= 2.5 MHz. SCK must be the pin after MOSI. Received bytes queue in the RX FIFO
    (2 deep, read them with `received`); `reply` queues answer bytes for the next frame
    (at most 2 before the frame starts; 0x00 is sent when none is queued)."""

    program = "spi/target.tas"

    def __init__(self, dev, eng, mosi, sck, cs, miso, mode=0):
        super().__init__(dev, eng)
        if sck != mosi + 1:
            raise ValueError("SCK must be the pin right after MOSI")
        if mode not in (0, 2):
            raise ValueError("the target program covers CPHA = 0 (modes 0 and 2)")
        dev.load(eng, self.program, **self.defines(sck, cs, mode))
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
    """The chip reading a PS/2 keyboard or mouse (the device makes the clock). Listens only,
    so it can share the pins with a Ps2Device engine. CLK must be the pin after DATA."""

    program = "ps2/host.tas"

    def __init__(self, dev, eng, data, clk):
        super().__init__(dev, eng)
        dev.load(eng, self.program)
        dev.configure(eng, **self.regs(data))
        self._start()

    @staticmethod
    def regs(data):
        return dict(pin=pincfg(in_base=data, jmp_pin=data), shift=shiftcfg(in_right=1))

    def read(self, n):
        """n frames as (byte, start_ok, parity_ok, stop_ok)."""
        from ..decode import ps2_word
        return [ps2_word(w) for w in self.dev.drain(self.eng, n)]


class CanTx(Driver):
    """CAN 2.0A data-frame transmitter. The SDK compiles the frame's fields into a program;
    the chip computes the CRC-15, inserts the stuff bits (line coder, CAN mode), drives the
    open-drain bus and checks the ACK slot. One transmitter at a time (arbitration between
    engines is shown by can/arbitrate.tas). `send` returns True when the frame was ACKed."""

    D = 2            # measured: `wait lcidle` passes D clocks before the CRC delimiter starts
                     # as seen by the bus, so the ACK is sampled exactly 75 % into its slot

    def __init__(self, dev, eng, tx, rx, bitrate=500_000):
        super().__init__(dev, eng)
        self.tx, self.rx, self.bit = tx, rx, dev.clocks(bitrate)

    @classmethod
    def program_text(cls, ident, data, bit):
        from ..frames import FrameProgram
        bits = [0] + [(ident >> (10 - i)) & 1 for i in range(11)] + [0, 0, 0]
        bits += [(len(data) >> (3 - i)) & 1 for i in range(4)]
        for byte in bytes(data):
            bits += [(byte >> (7 - i)) & 1 for i in range(8)]
        p = FrameProgram(msb_first=True)
        p.emit("set pins, 1")
        p.emit("set pindirs, 1")
        p.emit("lc flush")
        p.emit("crcinit")
        p.emit("wait 1 pin 0")                      # bus recessive
        p.line(bits, crc=True, start_after_first=True)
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
        return p.text(f"; CAN frame id {ident:#x}, {len(data)} data bytes (generated)\n")

    @staticmethod
    def regs(tx, rx, bit):
        return dict(pin=pincfg(set_base=tx, set_count=1, in_base=rx),
                    shift=shiftcfg(out_right=0, in_right=0),
                    lc=lccfg("nrz", tx, idle=1, stuff_n=5, stuff_mode=1), lcdiv=bit,
                    mask=1 << tx, od=1 << tx,
                    **{k: v for k, v in crc_regs("CRC-15/CAN").items() if k != "shift"})

    def send(self, ident, data):
        self._run_program(self.program_text(ident, data, self.bit),
                          self.regs(self.tx, self.rx, self.bit))
        return self.dev.drain(self.eng, 1)[0] & 1 == 0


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
        if body:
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


class EthTx(Driver):
    """10BASE-T Ethernet transmitter (IEEE 802.3 clause 14, logic level): Manchester at
    10 Mbit/s from the line coder (3 clocks per chip at 60 MHz), preamble, SFD, the frame,
    the FCS from the CRC unit (CRC-32), TP_IDL (the line held positive for 2.5 bit times after
    the last bit cell), then normal link pulses (100 ns) every `nlp_interval` clocks (16 ms =
    960000). TD+ / TD- are `pin` / `pin + 1`: a differential pair from the coder during the
    frame, both low (0 V) when idle. A real link needs a line driver and magnetics.
    Each frame is compiled into a program (the host link cannot stream 10 Mbit/s)."""

    TPIDL = 12       # measured: the line stays positive 2.5 bit times after the last bit cell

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
        p.emit("lc flush")
        p.emit("crcinit")
        p.line(pre[:32])
        p.emit("lc on")                                          # preamble starts at once
        p.line(pre[32:])
        p.line(data, crc=True)
        p.emit("mov x, crc")                                     # FCS, LSB first
        p.emit("mov osr, x")
        p.emit("out line, 32")
        p.emit("wait 1 lcidle")                                  # last bit sent: line goes to
        p.emit(f"set t, {cls.TPIDL}")                            # its idle level (positive) =
        p.emit("waitt 0")                                        # TP_IDL
        p.emit("lc off")                                         # then 0 V
        p.emit("push block")
        sub = max(1, nlp_interval // 16)
        p.label("nlp")
        p.emit("set pins, 1")                                    # link pulse: TD+ high
        p.emit(f"set t, {bit - 2}")                              # 100 ns
        p.emit("waitt 0")
        p.emit("set pins, 0")
        p.emit("set y, 15")
        p.label("gap")
        p.emit(f"set t, {sub}")
        p.emit("waitt 0")
        p.emit("jmp y--, gap")
        p.emit("jmp nlp")
        return p.text("; 10BASE-T frame (generated)\n")

    @staticmethod
    def regs(pin):
        c = crc_regs("CRC-32/ISO-HDLC")
        return dict(pin=pincfg(set_base=pin, set_count=2), shift=shiftcfg(out_right=1),
                    lc=lccfg("manchester", pin, idle=1, diff=1), lcdiv=3, mask=3 << pin,
                    cpoly=c["cpoly"], cinit=c["cinit"], ccfg=c["ccfg"], cxor=c["cxor"])

    def send(self, dst, src, ethertype, payload):
        """Send one frame, then keep sending link pulses until the next frame."""
        body = self.frame_bytes(dst, src, ethertype, payload)
        self._run_program(self.program_text(body, self.nlp), self.regs(self.pin))
        self.dev.drain(self.eng, 1)
        return body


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


__all__ = ["UartTx", "UartRx", "SpiHost", "I2cHost", "I2cBus", "SpiTarget", "JtagHost", "SwdHost", "Ps2Device", "Ps2Host", "CanTx", "CanRx", "UsbTx", "EthTx", "Crc", "LineTx", "LineRx"]
