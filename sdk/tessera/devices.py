# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Models of the devices at the other end of the wire, written from the protocol
specifications, never from Tessera's programs. They run on a `tessera.bench.Bench` beside
the Python chip model or the Verilog, and record what they saw so tests can check it.

Each model reacts to edges of the previous clock's levels (one clock of input delay, like a
real device's input register), so the chip must meet the protocol's timing with margin."""

from .bench import Device


class Script(Device):
    """Drives nets on a fixed schedule: events = [(clock, net, 0 / 1 / None), ...]."""

    def __init__(self, events):
        super().__init__()
        self.events = sorted(events, key=lambda e: e[0])

    def clock(self, lv, now):
        while self.events and self.events[0][0] <= now:
            _, net, v = self.events.pop(0)
            self.drive[net] = v


def _bits_msb(v, n):
    return [(v >> (n - 1 - i)) & 1 for i in range(n)]


class I2cDevice(Device):
    """I2C target with a register file: first written byte is the register pointer, later
    writes store and auto-increment; reads return mem[ptr++]. ACKs its address and every
    written byte. `stretch` holds SCL low for that many clocks after every ACK/NACK bit
    (clock stretching)."""

    def __init__(self, sda, scl, addr, mem=None, stretch=0):
        super().__init__()
        self.sda, self.scl, self.addr = sda, scl, addr
        self.mem = bytearray(mem if mem is not None else 256)
        self.stretch = stretch
        self.ptr = 0
        self.log = []               # ("start"|"stop"|("w", byte, acked)|("r", byte, host_ack))
        self.stretched = 0
        self._prev = (1, 1)
        self._k = 0                 # rising SCL edges in the current byte (0..9)
        self._mode = "idle"         # idle | addr | write | read | done
        self._shift = 0
        self._first = True
        self._out = 1               # our SDA drive (1 = released)
        self._hold = 0

    def clock(self, lv, now):
        sda, scl = lv[self.sda], lv[self.scl]
        psda, pscl = self._prev
        self._prev = (sda, scl)
        if self._hold:
            self._hold -= 1
            self.stretched += 1
        if scl and pscl and psda and not sda:                  # START / repeated START
            self.log.append("start")
            self._mode, self._k, self._shift, self._out = "addr", 0, 0, 1
        elif scl and pscl and not psda and sda:                # STOP
            self.log.append("stop")
            self._mode, self._out = "idle", 1
        elif scl and not pscl and self._mode != "idle":        # rising SCL: sample
            self._k += 1
            if self._k <= 8 and self._mode in ("addr", "write"):
                self._shift = (self._shift << 1 | sda) & 0xFF
            elif self._k == 9 and self._mode == "read":
                host_ack = sda == 0
                self.log.append(("r", self._shift, host_ack))
                if not host_ack:
                    self._mode = "done"
        elif not scl and pscl and self._mode != "idle":        # falling SCL: drive
            if self._k == 8:                                    # end of data bits
                if self._mode == "addr":
                    match = (self._shift >> 1) == self.addr
                    self.log.append(("w", self._shift, match))
                    if match:
                        self._out = 0
                        self._mode = "addr_r" if self._shift & 1 else "write"
                        self._first = True
                    else:
                        self._mode = "done"
                elif self._mode == "write":
                    self.log.append(("w", self._shift, True))
                    if self._first:
                        self.ptr, self._first = self._shift, False
                    else:
                        self.mem[self.ptr] = self._shift
                        self.ptr = (self.ptr + 1) & 0xFF
                    self._out = 0
                elif self._mode == "read":
                    self._out = 1                               # release for the host's ACK
            elif self._k == 9:                                  # end of the ACK bit
                self._k = 0
                self._out = 1
                self._hold = self.stretch
                if self._mode == "addr_r":
                    self._mode = "read"
                if self._mode == "read":
                    self._shift = self.mem[self.ptr]
                    self.ptr = (self.ptr + 1) & 0xFF
                    self._out = (self._shift >> 7) & 1
            elif self._mode == "read" and 1 <= self._k <= 7:
                self._out = (self._shift >> (7 - self._k)) & 1
        self.drive[self.sda] = None if self._out else 0
        self.drive[self.scl] = 0 if self._hold else None

    def bytes_written(self):
        return [e[1] for e in self.log if isinstance(e, tuple) and e[0] == "w"]


class SpiHostDevice(Device):
    """An outside SPI host in any mode: drives CS_N, SCK and MOSI. CPHA = 0: data is set half a
    period before the leading edge and both sides sample on the leading edge. CPHA = 1: both
    sides change data on the leading edge and sample on the trailing edge.
    `transfer(bytes)` queues one frame; `frames` collects (sent, received) as frames end."""

    def __init__(self, sck, cs, mosi, miso, half, cpol=0, gap=4, cpha=0):
        super().__init__()
        self.sck, self.cs, self.mosi, self.miso = sck, cs, mosi, miso
        self.half, self.cpol, self.gap, self.cpha = half, cpol, gap, cpha
        self.queue, self.frames = [], []
        self._t, self._plan = 0, None
        self.drive = {cs: 1, sck: cpol, mosi: 0}

    def transfer(self, data):
        self.queue.append(bytes(data))

    def busy(self):
        return bool(self.queue) or self._plan is not None

    def clock(self, lv, now):
        if self._plan is None:
            if not self.queue:
                return
            data = self.queue.pop(0)
            bits = [b for byte in data for b in _bits_msb(byte, 8)]
            h, ev = self.half, []
            t = 2 * h                                     # CS_N falls, first MOSI bit set
            for i, b in enumerate(bits):
                if self.cpha == 0:
                    ev.append((t - h, "mosi", b))         # data set half a period before
                    ev.append((t, "lead", "sample"))      # leading edge: both sides sample
                    ev.append((t + h, "trail", None))
                else:
                    ev.append((t, "lead", None))          # leading edge: data changes
                    ev.append((t, "mosi", b))
                    ev.append((t + h, "trail", "sample"))  # trailing edge: both sample
                t += 2 * h
            ev.append((t + h, "cs_up", None))
            self._plan, self._data, self._got, self._t = ev, data, [], 0
            self.drive[self.cs] = 0
        while self._plan and self._plan[0][0] <= self._t:
            _, kind, v = self._plan.pop(0)
            if kind == "mosi":
                self.drive[self.mosi] = v
            elif kind in ("lead", "trail"):
                self.drive[self.sck] = (1 - self.cpol) if kind == "lead" else self.cpol
                if v == "sample":
                    self._got.append(lv[self.miso])
            else:
                self.drive[self.cs] = 1
                got = bytes(int("".join(map(str, self._got[i:i + 8])), 2)
                            for i in range(0, len(self._got), 8))
                self.frames.append((self._data, got))
                self._plan = None
                return
        self._t += 1


# IEEE 1149.1 TAP controller: next state for TMS = 0 and TMS = 1
_TAP = {
    "TLR": ("RTI", "TLR"), "RTI": ("RTI", "SELDR"),
    "SELDR": ("CAPDR", "SELIR"), "CAPDR": ("SHDR", "EX1DR"), "SHDR": ("SHDR", "EX1DR"),
    "EX1DR": ("PAUSEDR", "UPDR"), "PAUSEDR": ("PAUSEDR", "EX2DR"), "EX2DR": ("SHDR", "UPDR"),
    "UPDR": ("RTI", "SELDR"),
    "SELIR": ("CAPIR", "TLR"), "CAPIR": ("SHIR", "EX1IR"), "SHIR": ("SHIR", "EX1IR"),
    "EX1IR": ("PAUSEIR", "UPIR"), "PAUSEIR": ("PAUSEIR", "EX2IR"), "EX2IR": ("SHIR", "UPIR"),
    "UPIR": ("RTI", "SELDR"),
}


class JtagTap(Device):
    """A JTAG TAP with a 4-bit IR: IDCODE (0b0001, selected by reset), USER (0b0010, an
    8-bit read/write register) and BYPASS (0b1111 and every other code). IR capture is 0b0001.
    TDO is driven only in Shift-IR / Shift-DR and changes on the falling edge of TCK."""

    IR_IDCODE, IR_USER, IR_BYPASS = 0b0001, 0b0010, 0b1111

    def __init__(self, tck, tms, tdi, tdo, idcode=0x4BA00477):
        super().__init__()
        self.tck, self.tms, self.tdi, self.tdo, self.idcode = tck, tms, tdi, tdo, idcode
        self.state, self.ir, self.user = "TLR", self.IR_IDCODE, 0
        self._sr, self._n, self._prev = 0, 1, 0
        self.visited = []

    def _dr(self):
        if self.ir == self.IR_IDCODE:
            return self.idcode, 32
        if self.ir == self.IR_USER:
            return self.user, 8
        return 0, 1

    def clock(self, lv, now):
        tck = lv[self.tck]
        if tck and not self._prev:                     # rising edge
            st, tms, tdi = self.state, lv[self.tms], lv[self.tdi]
            if st in ("SHDR", "SHIR"):
                self._sr = (self._sr >> 1) | (tdi << (self._n - 1))
            if st == "CAPDR":
                self._sr, self._n = self._dr()
            elif st == "CAPIR":
                self._sr, self._n = 0b0001, 4
            nxt = _TAP[st][tms]
            if nxt == "UPDR" and self.ir == self.IR_USER:
                self.user = self._sr & 0xFF
            elif nxt == "UPIR":
                self.ir = self._sr & 0xF
            elif nxt == "TLR":
                self.ir = self.IR_IDCODE
            self.state = nxt
            self.visited.append(nxt)
        elif self._prev and not tck:                   # falling edge: TDO
            self.drive[self.tdo] = (self._sr & 1) if self.state in ("SHDR", "SHIR") else None
        self._prev = tck


class SwdTarget(Device):
    """An Arm SW-DP (ADIv5): starts in JTAG mode; a line reset (>= 50 ones), the JTAG-to-SWD
    sequence 0xE79E and another line reset select SWD. Then it answers requests: DPIDR
    (read 0x0), ABORT (write 0x0), CTRL/STAT (0x4, read/write), SELECT (write 0x8),
    RDBUFF (read 0xC). AP accesses answer FAULT. Bad request parity: no answer.
    Changes SWDIO just after the rising edge and samples it on the rising edge."""

    def __init__(self, swclk, swdio, dpidr=0x2BA01477):
        super().__init__()
        self.swclk, self.swdio, self.dpidr = swclk, swdio, dpidr
        self.ctrl, self.select = 0, 0
        self.mode, self.state = "jtag", "reset"
        self._ones, self._hist, self._prev = 0, 0, 0
        self._plan = []                 # bits to drive after the next rising edges
        self._rx = []
        self.log = []

    def clock(self, lv, now):
        clk, dio = lv[self.swclk], lv[self.swdio]
        rising = clk and not self._prev
        self._prev = clk
        if not rising:
            return
        if self._plan:                                   # we are talking: next bit
            v = self._plan.pop(0)
            self.drive[self.swdio] = v
            if v is None and self.state == "wdata":
                self._rx = []
            return
        bit = dio
        self._ones = self._ones + 1 if bit else 0
        self._hist = ((self._hist >> 1) | bit << 15) & 0xFFFF
        if self._ones >= 50:
            self.state = "reset"
            return
        if self.mode == "jtag":
            if self._hist == 0xE79E:
                self.mode = "swd_pending"
                self.log.append("jtag-to-swd")
            return
        if self.state == "reset":
            if bit == 0:
                if self.mode == "swd_pending":
                    self.mode = "swd"
                self.state = "idle"
            return
        if self.mode != "swd":
            return
        if self.state == "idle":
            if bit:
                self.state, self._rx = "req", [1]
            return
        self._rx.append(bit)
        if self.state == "req" and len(self._rx) == 8:
            self._request(self._rx)
        elif self.state == "wdata" and len(self._rx) == 33:
            data = sum(b << i for i, b in enumerate(self._rx[:32]))
            ok = (sum(self._rx[:32]) & 1) == self._rx[32]
            self._write(self._addr, data) if ok else None
            self.log.append(("w", self._addr, data, ok))
            self.state = "idle"

    def _request(self, r):
        start, apndp, rnw, a2, a3, par, stop, park = r
        if not (start == 1 and stop == 0 and park == 1 and (apndp + rnw + a2 + a3 + par) % 2 == 0):
            self.log.append(("bad request", r))
            self.state = "idle"
            return
        addr = a2 << 2 | a3 << 3
        ack = [0, 0, 1] if apndp else [1, 0, 0]          # OK = 0b001 (bit 0 first), FAULT = 0b100
        # One entry per following rising edge: what we drive after it (None = released).
        # The turnaround cycle comes first; the host samples ACK[0] before the next rising edge.
        plan = list(ack)
        if apndp:
            self.log.append(("fault", addr))
            plan += [None, None]
            self.state = "idle"
        elif rnw:
            data = self._read(addr)
            bits = [(data >> i) & 1 for i in range(32)]
            plan += bits + [sum(bits) & 1, None, None]       # parity, then turnaround
            self.log.append(("r", addr, data))
            self.state = "idle"
        else:
            plan += [None, None]                             # turnaround back to the host
            self._addr = addr
            self.state = "wdata"
        self._plan = plan

    def _read(self, addr):
        return {0x0: self.dpidr, 0x4: self.ctrl, 0xC: 0}.get(addr, 0)

    def _write(self, addr, data):
        if addr == 0x4:
            self.ctrl = data
        elif addr == 0x8:
            self.select = data


def ps2_frame(byte):
    """Start, 8 data bits LSB first, odd parity, stop."""
    data = [(byte >> i) & 1 for i in range(8)]
    return [0] + data + [1 - (sum(data) & 1)] + [1]


class Ps2Keyboard(Device):
    """A PS/2 keyboard: sends queued bytes as frames (makes CLK, open drain, at `half` clocks
    per half period; changes DATA in the middle of CLK high; waits while the host inhibits by
    holding CLK low). Also takes commands from the host: after the host has held CLK low for
    at least `min_inhibit` clocks, pulled DATA low and released CLK, it clocks in 8 data bits,
    parity and stop (sampling DATA while CLK is high), acknowledges by pulling DATA low for
    one more clock pulse, and answers: 0xFA for every good command (plus 0xAA after 0xFF
    reset, 0xAB 0x83 after 0xF2 read ID; 0xEE echo answers 0xEE), 0xFE (resend) on a bad
    parity or stop bit. `commands` records (byte, parity_ok, stop_ok)."""

    def __init__(self, clk, data, half, min_inhibit=6000):
        super().__init__()
        self.clk, self.data, self.half, self.min_inhibit = clk, data, half, min_inhibit
        self.queue, self.sent, self.commands = [], [], []
        self._ev, self._t, self._mode = [], 0, "idle"
        self._host_low, self._prev_clk = 0, 1
        self._bits = []

    def send(self, data):
        self.queue += list(bytes(data))

    def busy(self):
        return bool(self.queue or self._ev)

    def _reply(self, cmd, ok):
        if not ok:
            return [0xFE]
        return {0xFF: [0xFA, 0xAA], 0xF2: [0xFA, 0xAB, 0x83], 0xEE: [0xEE]}.get(cmd, [0xFA])

    def clock(self, lv, now):
        clk, data = lv[self.clk], lv[self.data]
        driving_clk = self.drive.get(self.clk) == 0
        if not clk and not driving_clk:
            self._host_low += 1                          # someone else holds CLK low
        elif clk:
            if self._host_low >= self.min_inhibit and not data and not self._ev:
                self._start_rx()                         # request to send
            self._host_low = 0
        if not self._ev:
            if not self.queue or not clk or not data or self._host_low:
                return
            byte = self.queue.pop(0)
            h, t, ev = self.half, 0, []
            for b in ps2_frame(byte):
                ev += [(t + h // 2, "data", b), (t + h, "clk", 0), (t + 2 * h, "clk", None)]
                t += 2 * h
            ev.append((t + 2 * h, "done", byte))
            self._ev, self._t, self._mode = ev, 0, "tx"
        while self._ev and self._ev[0][0] <= self._t:
            _, kind, v = self._ev.pop(0)
            if kind == "data":
                self.drive[self.data] = None if v else 0
            elif kind == "clk":
                self.drive[self.clk] = v
            elif kind == "sample":
                self._bits.append(data)
            elif kind == "done":
                self.drive[self.data] = None
                self.sent.append(v)
            elif kind == "cmd_done":
                b = self._bits
                byte = sum(x << i for i, x in enumerate(b[:8]))
                par_ok, stop_ok = (sum(b[:9]) & 1) == 1, b[9] == 1
                self.commands.append((byte, par_ok, stop_ok))
                self.queue += self._reply(byte, par_ok and stop_ok)
        self._t += 1

    def _start_rx(self):
        h, t, ev = self.half, self.half, []
        for _ in range(10):                              # 8 data, parity, stop
            ev += [(t, "clk", 0), (t + h, "clk", None), (t + h + h // 2, "sample", None)]
            t += 2 * h
        ev += [(t, "data", 0), (t + h // 2, "clk", 0), (t + h // 2 + h, "clk", None),
               (t + 2 * h, "data", 1), (t + 2 * h + 1, "cmd_done", None)]
        self._ev, self._t, self._bits, self._mode = ev, 0, [], "rx"


class CanNode(Device):
    """A CAN 2.0A node on a wired-AND bus net (written from ISO 11898-1): receives every frame
    (hard sync on SOF after bus idle, resync on recessive-to-dominant edges, sample at 75 %),
    checks stuffing and CRC-15 and drives the ACK slot dominant when the CRC is right.
    `send(id, data)` transmits a frame once the bus has been idle 11 bits and records whether
    someone acknowledged it in `acked`."""

    def __init__(self, bus, bit, ack=True):
        super().__init__()
        self.bus, self.bit, self.do_ack = bus, bit, ack
        self.rx, self.acked, self.queue = [], [], []
        self._idle, self._prev = 0, 1
        self._raw, self._nominal, self._acking = None, 0, None
        self._tx, self._tx_t = None, 0

    def send(self, ident, data):
        from .decode import can_frame_bits, stuff
        self.queue.append(stuff(can_frame_bits(ident, data), 5, 1) + [1] * 10)

    def busy(self):
        return bool(self.queue or self._tx)

    def clock(self, lv, now):
        from .decode import _can_parse, can_crc_end
        b, B = lv[self.bus], self.bit
        # ---- transmitter ----
        if self._tx is None and self.queue and self._raw is None and self._idle >= 11 * B:
            self._tx, self._tx_t = self.queue.pop(0), 0
        if self._tx is not None:
            k = self._tx_t // B
            if k < len(self._tx):
                self.drive[self.bus] = 0 if self._tx[k] == 0 else None
                ack_bit = len(self._tx) - 9                  # ACK slot index
                if k == ack_bit and self._tx_t % B == (3 * B) // 4:
                    self.acked.append(b == 0)
                self._tx_t += 1
            else:
                self.drive[self.bus] = None
                self._tx = None
        # ---- receiver ----
        falling = self._prev == 1 and b == 0
        self._prev = b
        if self._raw is None:
            if falling and self._idle >= 11 * B:
                self._raw, self._nominal = [], now
            self._idle = self._idle + 1 if b else 0
        else:
            self._idle = self._idle + 1 if b else 0
            pos = now - self._nominal
            if falling:                                      # resynchronize on every edge
                self._nominal, pos = now, 0
            if pos == (3 * B) // 4:
                self._raw.append(b)
                end = can_crc_end(self._raw)
                if (end is not None and len(self._raw) == end + 1 and self.do_ack
                        and self._tx is None and can_crc_end(self._raw, check=True)):
                    self._acking = self._nominal + B         # the ACK slot is the next bit
                fr = _can_parse(self._raw)
                if fr:
                    self.rx.append(fr)
                    self._raw = None
            if pos == B - 1:
                self._nominal = now + 1
        if self._acking is not None and self._tx is None:
            if self._acking <= now < self._acking + B:
                self.drive[self.bus] = 0
            elif now >= self._acking + B:
                self.drive[self.bus] = None
                self._acking = None


class UsbHostDevice(Device):
    """Sends USB packets on a D+ / D- pair (written from the USB 2.0 specification): SYNC, PID,
    token fields + CRC5 or data + CRC16, NRZI (a 0 is a transition), a 0 stuffed after six 1s,
    EOP (SE0 for two bit times, then J), then idle J. Full speed: J = D+ high; low speed:
    J = D- high. `bit` clocks per bit (5 at 12 Mbit/s, 40 at 1.5 Mbit/s). Packets are sent
    `gap` bit times apart."""

    def __init__(self, dp, dm, bit, low_speed=False, gap=4):
        super().__init__()
        self.dp, self.dm, self.bit, self.low, self.gap = dp, dm, bit, low_speed, gap
        self.queue, self.sent = [], []
        self._levels, self._t = [], 0
        self._idle()

    def _line(self, sym):                         # sym: "J", "K" or "0" (SE0)
        if sym == "0":
            return 0, 0
        j = (0, 1) if self.low else (1, 0)
        return j if sym == "J" else (1 - j[0], 1 - j[1])

    def _idle(self):
        self.drive[self.dp], self.drive[self.dm] = self._line("J")

    def send(self, pid, addr=None, endp=None, data=None):
        from .decode import stuff, usb_packet_bits
        bits = stuff([0, 0, 0, 0, 0, 0, 0, 1] + usb_packet_bits(pid, addr, endp, data), 6, 0)
        syms, cur = [], "J"
        for b in bits:
            if b == 0:
                cur = "K" if cur == "J" else "J"
            syms.append(cur)
        syms += ["0", "0", "J"] + ["J"] * self.gap
        self.queue.append(syms)
        self.sent.append((pid, addr, endp, data))

    def busy(self):
        return bool(self.queue or self._levels)

    def clock(self, lv, now):
        if not self._levels:
            if not self.queue:
                return
            self._levels, self._t = self.queue.pop(0), 0
        k = self._t // self.bit
        if k < len(self._levels):
            self.drive[self.dp], self.drive[self.dm] = self._line(self._levels[k])
            self._t += 1
        else:
            self._levels = []
            self._idle()


class EthPhy(Device):
    """Sends 10BASE-T frames (IEEE 802.3 clause 14, logic level) on one net, high = positive:
    Manchester (a 1 is low-to-high at mid-bit), `bit` clocks per bit (6 at 60 MHz), 7 bytes of
    preamble + SFD, the frame, its FCS (zlib CRC-32, LSB first), then TP_IDL (positive for
    2.5 bit times after the last bit cell) and idle (0). `corrupt` flips one FCS bit."""

    def __init__(self, net, bit=6, gap=96):
        super().__init__()
        self.net, self.bit, self.gap = net, bit, gap
        self.queue, self._chips, self._t = [], [], 0
        self.drive[net] = 0

    def send(self, frame, corrupt=False):
        import zlib
        fcs = zlib.crc32(bytes(frame)) ^ (1 if corrupt else 0)
        data = b"\x55" * 7 + b"\xd5" + bytes(frame) + fcs.to_bytes(4, "little")
        half = self.bit // 2
        chips = []
        for byte in data:
            for i in range(8):
                b = (byte >> i) & 1
                chips += [1 - b] * half + [b] * half
        chips += [1] * (5 * half) + [0] * (self.gap * self.bit)
        self.queue.append(chips)

    def busy(self):
        return bool(self.queue or self._chips)

    def clock(self, lv, now):
        if not self._chips:
            if not self.queue:
                return
            self._chips, self._t = self.queue.pop(0), 0
        if self._t < len(self._chips):
            self.drive[self.net] = self._chips[self._t]
            self._t += 1
        else:
            self._chips = []
            self.drive[self.net] = 0
