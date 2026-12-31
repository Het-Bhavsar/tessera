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
                    self._shift = self._next_read()
                    self._out = (self._shift >> 7) & 1
            elif self._mode == "read" and 1 <= self._k <= 7:
                self._out = (self._shift >> (7 - self._k)) & 1
        self.drive[self.sda] = None if self._out else 0
        self.drive[self.scl] = 0 if self._hold else None

    def _next_read(self):
        v = self.mem[self.ptr]
        self.ptr = (self.ptr + 1) & 0xFF
        return v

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


class UsbHostController(Device):
    """The other end of the cable for a USB device: a low-speed (or full-speed) host written from
    the USB 2.0 specification, chapters 5, 7, 8 and 9. It drives the bus reset and the 1 ms
    keep-alives, runs whole transactions (token, data, handshake) with the data toggles, retries a
    transaction three times, and calls a device silent when no packet starts within 18 bit times.
    `run(script)` takes a generator that yields the calls below; `log` keeps every transaction and
    `turnaround` the device's answer times, in bit times from the end of the host's packet.

        def script(h):
            yield from h.reset()
            data = yield from h.control_in(0x80, 6, 0x0100, 0, 18)
    """

    class Stall(Exception):
        pass

    class Silent(Exception):
        pass

    def __init__(self, dp, dm, bit, low_speed=True, gap=3, keepalive=None, stretch=1.0):
        super().__init__()
        self.dp, self.dm, self.bit, self.low, self.gap = dp, dm, bit, low_speed, gap
        self.ka_first = False            # True: every token two bit times after a keep-alive
        self.stretch = stretch           # the host's clock error: 1.01 = 1 % slow
        self.keepalive = keepalive if keepalive is not None else 1500 * bit      # 1 ms
        self.addr, self.toggle, self.log, self.turnaround = 0, {}, [], []
        self.corrupt = None              # function(kind) -> True to damage the next packet sent
        self._gen, self._send, self._tx, self._t = None, None, [], 0
        self._listen, self._rec, self._idle_since, self._last_ka = False, None, 0, 0
        self.result, self.error = None, None

    # ---- line level ----
    def _line(self, sym):
        if sym == "0":
            return 0, 0
        j = (0, 1) if self.low else (1, 0)
        return j if sym == "J" else (1 - j[0], 1 - j[1])

    def _release(self):
        self.drive[self.dp] = self.drive[self.dm] = None

    def run(self, script):
        self._gen, self.result, self.error = script(self), None, None
        self._send = "start"

    def busy(self):
        return self._gen is not None

    def _advance(self, value=None):
        try:
            cmd = next(self._gen) if self._send == "start" else self._gen.send(value)
        except StopIteration as e:
            self.result, self._gen = e.value, None
            return
        except Exception as e:                       # reported by the test, not lost in a clock hook
            self.error, self._gen = e, None
            return
        self._send = None
        if cmd[0] == "tx":                           # symbols, one per bit time
            self._tx, self._t = cmd[1], 0
            self._listen = cmd[2]
        else:                                        # ("wait", clocks)
            self._tx, self._t = None, cmd[1]
            self._listen = False

    def clock(self, lv, now):
        if self._gen is None:
            return
        if self._rec is not None:                    # listening for the device's packet
            rec = self._rec
            rec.append((lv[self.dp], lv[self.dm]))
            j = self._line("J")
            if self._start is None:
                if rec[-1] != j and rec[-1] == self._line("K"):
                    self._start = len(rec)
                    self.turnaround.append(len(rec) / self.bit)
                elif len(rec) > 18 * self.bit:
                    self._rec = None
                    self._advance(None)
            elif rec[-1] == j and rec[-2] == (0, 0):
                from .decode import usb_decode
                pad = [j] * (2 * self.bit)
                tr = pad + rec + pad
                self._rec = None
                pk = usb_decode([a for a, _ in tr], [b for _, b in tr], self.bit, self.low)
                self._advance(pk[0] if len(pk) == 1 else {"name": "garbage", "packets": pk})
            elif len(rec) > 200 * self.bit:
                self._rec = None
                self._advance({"name": "babble"})
            return
        if self._send == "start":
            self._advance()
            return
        if self._tx is None:
            self._t -= 1
            if self._t <= 0:
                self._advance()
            return
        k = int(self._t / (self.bit * self.stretch))
        if k < len(self._tx):
            self.drive[self.dp], self.drive[self.dm] = self._line(self._tx[k])
            self._t += 1
            return
        self._release()
        if self._listen:
            self._rec, self._start = [], None
            # the last symbol was the J that ends the packet: its bit time counts as waiting time
            self._rec += [self._line("J")] * self.bit
        else:
            self._advance()

    # ---- packets ----
    def _packet(self, kind, listen, addr=None, endp=None, data=None):
        from .decode import stuff, usb_packet_bits
        pid = {"OUT": 1, "IN": 9, "SETUP": 13, "DATA0": 3, "DATA1": 11, "ACK": 2}[kind]
        raw = usb_packet_bits(pid, addr, endp, data)
        if self.corrupt and self.corrupt(kind):
            raw[-3] ^= 1
        bits = stuff([0, 0, 0, 0, 0, 0, 0, 1] + raw, 6, 0)
        syms, cur = [], "J"
        for b in bits:
            if b == 0:
                cur = "K" if cur == "J" else "J"
            syms.append(cur)
        return (yield ("tx", syms + ["0", "0", "J"], listen))

    def idle(self, bits):
        """Let `bits` bit times pass, with a keep-alive (a bare end-of-packet) every 1 ms."""
        clocks = bits * self.bit
        while clocks > 0:
            step = min(clocks, self.keepalive)
            yield ("wait", step)
            clocks -= step
            if clocks > 0:
                yield ("tx", ["0", "0", "J"], False)

    def foreign(self, address=9):
        """A transaction with another device on the same bus: this chip must stay silent."""
        real, self.addr = self.addr, address
        yield from self._packet("SETUP", False, addr=address, endp=0)
        yield ("wait", self.gap * self.bit)
        yield from self._packet("DATA0", False, data=bytes([0, 5, 77, 0, 0, 0, 0, 0]))
        yield ("wait", self.gap * self.bit)
        yield from self._packet("ACK", False)
        yield ("wait", self.gap * self.bit)
        pk = yield from self._packet("IN", True, addr=address, endp=0)
        assert pk is None, pk
        yield from self._packet("ACK", False)
        self.addr = real

    def reset(self, ms=0.02):
        """Both lines low (at least 10 ms on a real bus; shorter here), then recovery time."""
        self.addr, self.toggle = 0, {}
        yield ("wait", 4 * self.bit)                 # let the device finish its last packet
        yield ("tx", ["0"] * int(ms * 1500) + ["J"], False)
        yield from self.idle(40)

    def transaction(self, kind, endp, data=None, toggle=0):
        """One SETUP, OUT or IN transaction. Returns True / bytes, "NAK", or raises."""
        for attempt in range(3):
            if self.ka_first:                        # a frame starts: keep-alive, then the token
                yield ("wait", 3 * self.bit)
                yield ("tx", ["0", "0", "J"], False)
            yield ("wait", (1 if self.ka_first else self.gap) * self.bit)
            pk = yield from self._packet(kind, kind == "IN", addr=self.addr, endp=endp)
            if kind != "IN":
                yield ("wait", self.gap * self.bit)
                pk = yield from self._packet(f"DATA{toggle}", True, data=data)
            self.log.append((kind, self.addr, endp, data, pk and pk["name"], pk and pk.get("data")))
            if pk is None or not pk.get("pid_ok") or not pk.get("stuff_ok"):
                continue
            if pk["name"] == "NAK":
                return "NAK"
            if pk["name"] == "STALL":
                raise self.Stall(kind)
            if kind != "IN":
                assert pk["name"] == "ACK", pk
                return True
            assert pk["name"] in ("DATA0", "DATA1"), pk
            if not pk["crc_ok"]:
                continue
            yield ("wait", self.gap * self.bit)
            yield from self._packet("ACK", False)
            if pk["name"] != f"DATA{toggle}":            # a repeat of the last packet: drop it
                continue
            return pk["data"]
        raise self.Silent(f"{kind} to address {self.addr} endpoint {endp}: no valid answer")

    def control_in(self, rtype, req, value, index, length):
        setup = bytes([rtype, req]) + b"".join(v.to_bytes(2, "little") for v in (value, index, length))
        yield from self.transaction("SETUP", 0, setup, 0)
        out, tog = b"", 1
        while len(out) < length:
            d = yield from self._retry_nak("IN", 0, None, tog)
            out += d
            tog ^= 1
            if len(d) < 8:
                break
        yield from self._retry_nak("OUT", 0, b"", 1)
        return out

    def control_out(self, rtype, req, value, index):
        setup = bytes([rtype, req]) + b"".join(v.to_bytes(2, "little") for v in (value, index, 0))
        yield from self.transaction("SETUP", 0, setup, 0)
        d = yield from self._retry_nak("IN", 0, None, 1)
        assert d == b"", d

    def _retry_nak(self, kind, endp, data, toggle):
        for _ in range(50):
            r = yield from self.transaction(kind, endp, data, toggle)
            if r != "NAK":
                return r
            yield from self.idle(20)
        raise self.Silent(f"{kind} endpoint {endp}: NAK 50 times")

    def interrupt_in(self, endp):
        """One poll. Returns the report or None (NAK)."""
        tog = self.toggle.get(endp, 0)
        d = yield from self.transaction("IN", endp, None, tog)
        if d == "NAK":
            return None
        self.toggle[endp] = tog ^ 1
        return d

    def enumerate(self, address=5):
        """The requests a Linux host makes for a new low-speed HID device, in its order. Returns
        everything it learned."""
        got = {}
        yield from self.reset()
        got["device8"] = yield from self.control_in(0x80, 6, 0x0100, 0, 64)
        yield from self.reset()
        yield from self.control_out(0x00, 5, address, 0)
        yield from self.idle(100)                    # 2 ms on a real bus
        self.addr = address
        got["device"] = yield from self.control_in(0x80, 6, 0x0100, 0, 18)
        try:
            yield from self.control_in(0x80, 6, 0x0600, 0, 10)      # not a device this chip knows
            got["qualifier"] = "answered"
        except self.Stall:
            got["qualifier"] = "STALL"
        got["config9"] = yield from self.control_in(0x80, 6, 0x0200, 0, 9)
        total = int.from_bytes(got["config9"][2:4], "little")
        got["config"] = yield from self.control_in(0x80, 6, 0x0200, 0, total)
        got["languages"] = yield from self.control_in(0x80, 6, 0x0300, 0, 255)
        lang = int.from_bytes(got["languages"][2:4], "little")
        got["product"] = (yield from self.control_in(0x80, 6, 0x0300 | got["device"][15], lang, 255))[2:].decode("utf-16-le")
        yield from self.control_out(0x00, 9, got["config"][5], 0)
        yield from self.control_out(0x21, 10, 0, 0)
        n = int.from_bytes(got["config"][25:27], "little")
        got["report"] = yield from self.control_in(0x81, 6, 0x2200, 0, n)
        return got


class EthPhy(Device):
    """Sends 10BASE-T frames (IEEE 802.3 clause 14, logic level) on one net, high = positive:
    Manchester (a 1 is low-to-high at mid-bit), `bit` clocks per bit (6 at 60 MHz), 7 bytes of
    preamble + SFD, the frame, its FCS (zlib CRC-32, LSB first), then TP_IDL (positive for
    2.5 bit times after the last bit cell) and idle (0). `corrupt` flips one FCS bit.
    `inverted`: high = negative, and idle is 1. `rest_high`: high = positive, but idle is 1 (an
    RS-485 receiver on the line, as on the bench)."""

    def __init__(self, net, bit=6, gap=96, inverted=0, rest_high=0):
        super().__init__()
        self.net, self.bit, self.gap, self.inv = net, bit, gap, int(inverted)
        self.queue, self._chips, self._t = [], [], 0
        self.quiet = self.inv or int(rest_high)
        self.drive[net] = self.quiet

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
        chips += [1] * (5 * half) + [self.quiet ^ self.inv] * (self.gap * self.bit)
        self.queue.append(chips)

    def busy(self):
        return bool(self.queue or self._chips)

    def clock(self, lv, now):
        if not self._chips:
            if not self.queue:
                return
            self._chips, self._t = self.queue.pop(0), 0
        if self._t < len(self._chips):
            self.drive[self.net] = self._chips[self._t] ^ self.inv
            self._t += 1
        else:
            self._chips = []
            self.drive[self.net] = self.quiet


# ---------------- added 18 Dec 2026 ----------------

class Ws2812Chain(Device):
    """WS2812B LEDs daisy-chained on one data net (datasheet timing: T0H 0.4 us, T1H 0.8 us,
    T0L 0.85 us, T1L 0.45 us, each +-150 ns; reset/latch: low for more than 50 us). The first
    LED keeps the first 24 bits (G, R, B, MSB first) after a latch and passes the rest on.
    Timing outside the windows is recorded in `errors`; latched frames in `frames`."""

    def __init__(self, net, n, clock_hz=60_000_000):
        super().__init__()
        us = clock_hz / 1e6
        self.net, self.n = net, n
        self.t0h, self.t1h = (0.25 * us, 0.55 * us), (0.65 * us, 0.95 * us)
        self.tlow_min, self.latch = 0.3 * us, 50 * us
        self.split = 0.625 * us
        self.prev, self.edge = 0, 0
        self.bits, self.frames, self.errors = [], [], []

    def clock(self, lv, now):
        v = lv[self.net]
        if v != self.prev:
            dur = now - self.edge
            if v == 0:                                  # end of a high time: one bit
                if self.t0h[0] <= dur <= self.t0h[1]:
                    self.bits.append(0)
                elif self.t1h[0] <= dur <= self.t1h[1]:
                    self.bits.append(1)
                else:
                    self.errors.append(("high", now, dur))
                    self.bits.append(int(dur > self.split))
            elif self.bits and dur < self.tlow_min:
                self.errors.append(("low", now, dur))
            self.prev, self.edge = v, now
        elif v == 0 and self.bits and now - self.edge > self.latch:
            leds = []
            for i in range(min(self.n, len(self.bits) // 24)):
                w = 0
                for b in self.bits[24 * i:24 * i + 24]:
                    w = w << 1 | b
                leds.append(((w >> 8) & 0xFF, w >> 16, w & 0xFF))   # (r, g, b)
            self.frames.append(leds)
            self.bits = []


class DmxReceiver(Device):
    """DMX512 receiver (ANSI E1.11): BREAK = line low for >= 88 us, MARK AFTER BREAK high for
    >= 8 us, then 8N2 slots at 250 kbit/s sampled mid-bit (both stop bits must be high).
    `packets` holds (start code, slot bytes); `errors` framing or timing errors."""

    def __init__(self, net, clock_hz=60_000_000):
        super().__init__()
        self.net = net
        self.bit = clock_hz / 250_000
        self.brk, self.mab = 88e-6 * clock_hz, 8e-6 * clock_hz
        self.prev, self.fall, self.rise = None, 0, 0
        self.samples, self.frame = [], []
        self.packets, self.errors = [], []
        self.after_break = False

    def clock(self, lv, now):
        v = lv[self.net]
        if self.prev is None:          # the level at power-up is not an edge
            self.prev = v
            return
        if self.samples:
            if now >= self.samples[0]:
                self.samples.pop(0)
                self.frame.append(v)
                if not self.samples:
                    self._frame_done()
        if v != self.prev:
            if v == 1:
                if now - self.fall >= self.brk:
                    self.packets.append([None, bytearray()])
                    self.after_break = True
                    self.samples, self.frame = [], []
                self.rise = now
            elif not self.samples:
                if self.after_break and now - self.rise < self.mab:
                    self.errors.append(("mab", now, now - self.rise))
                self.after_break = False
                self.fall = now
                self.samples = [round(now + (k + 0.5) * self.bit) for k in range(1, 11)]
                self.frame = []
            self.prev = v

    def _frame_done(self):
        bits, stops = self.frame[:8], self.frame[8:]
        if stops != [1, 1]:
            if any(bits):
                self.errors.append(("framing", bits, stops))
            return                                      # zeros + low stop: a BREAK
        b = sum(x << i for i, x in enumerate(bits))
        if self.packets:
            if self.packets[-1][0] is None:
                self.packets[-1][0] = b
            else:
                self.packets[-1][1].append(b)


def crc8_maxim(data):
    """CRC-8/MAXIM-DOW (Dallas 1-Wire): poly x^8 + x^5 + x^4 + 1, reflected, init 0."""
    c = 0
    for byte in data:
        c ^= byte
        for _ in range(8):
            c = (c >> 1) ^ 0x8C if c & 1 else c >> 1
    return c


class OneWireDevice(Device):
    """1-Wire device at standard speed (Maxim timing), DS18B20-like: 64-bit ROM (family 0x28,
    48-bit serial, CRC-8), scratchpad with a temperature. Reset = low for >= 480 us (accepted
    from 440 us); presence pulse 30 us after the rising edge, 120 us long. Every slot starts at
    the host's falling edge; written bits are sampled 30 us later; to send a 0 the device holds
    the line low for 30 us. ROM commands READ ROM 0x33, SKIP ROM 0xCC, MATCH ROM 0x55; function
    commands READ SCRATCHPAD 0xBE, CONVERT T 0x44. Records `log` of (command, bytes)."""

    def __init__(self, net, serial=0x0000_0A1B_2C3D, temp_c16=0x0191, clock_hz=60_000_000):
        super().__init__()
        us = clock_hz / 1e6
        self.net, self.us = net, us
        rom = bytes([0x28]) + serial.to_bytes(6, "little")
        self.rom = rom + bytes([crc8_maxim(rom)])
        sp = bytes([temp_c16 & 0xFF, temp_c16 >> 8, 0x4B, 0x46, 0x7F, 0xFF, 0x0F, 0x10])
        self.scratch = sp + bytes([crc8_maxim(sp)])
        self.prev, self.fall, self.line_fall = 1, 0, 0
        self.release_at = None
        self.sample_at = None
        self.presence_at = None
        self.state, self.rx, self.tx = "idle", [], []
        self.log, self.resets, self.errors = [], 0, []

    def clock(self, lv, now):
        v = lv[self.net]
        if self.presence_at is not None and now >= self.presence_at:
            self.drive[self.net] = 0
            self.release_at, self.presence_at = now + round(120 * self.us), None
        if self.release_at is not None and now >= self.release_at:
            self.drive[self.net] = None
            self.release_at = None
        if self.sample_at is not None and now >= self.sample_at:
            self.sample_at = None
            self._bit_in(v)
        if v != self.prev:
            if v == 0:
                self.line_fall = now
            if v == 0 and self.drive.get(self.net) is None and self.release_at is None:
                self.fall = now                          # host starts a slot (or a reset)
                if self.state == "send" and self.tx:
                    if self.tx.pop(0) == 0:
                        self.drive[self.net] = 0
                        self.release_at = now + round(30 * self.us)
                    if not self.tx:
                        self.state = "idle"
                elif self.state in ("rom", "match", "func"):
                    self.sample_at = now + round(30 * self.us)
            elif v == 1 and now - self.line_fall >= 440 * self.us:
                self.resets += 1
                self.sample_at = None
                self.state, self.rx, self.tx = "rom", [], []
                self.presence_at = now + round(30 * self.us)
            self.prev = v

    def _bit_in(self, b):
        self.rx.append(b)
        if self.state == "match" and len(self.rx) == 64:
            got = bytes(sum(self.rx[8 * i + k] << k for k in range(8)) for i in range(8))
            self.rx = []
            self.log.append(("match", got))
            self.state = "func" if got == self.rom else "idle"
            return
        if self.state == "match" or len(self.rx) < 8:
            return
        byte = sum(x << i for i, x in enumerate(self.rx))
        self.rx = []
        if self.state == "rom":
            self.log.append(("rom", byte))
            if byte == 0x33:
                self._send(self.rom)
            elif byte == 0xCC:
                self.state = "func"
            elif byte == 0x55:
                self.state = "match"
            else:
                self.errors.append(("rom command", byte))
                self.state = "idle"
        elif self.state == "func":
            self.log.append(("func", byte))
            if byte == 0xBE:
                self._send(self.scratch)
            elif byte != 0x44:
                self.errors.append(("function command", byte))
                self.state = "idle"

    def _send(self, data):
        self.tx = [(byte >> i) & 1 for byte in data for i in range(8)]
        self.state = "send"


class DaliGear(Device):
    """DALI control gear (IEC 62386-101/102 subset, logic level, bus idle high) at a short
    address. Forward frames: Manchester, 1 = low then high, half-bit TE; every edge interval
    must be TE or 2 TE within +-10 %. Applies DAPC (S = 0) and commands OFF 0x00,
    RECALL MAX 0x05; answers QUERY CONTROL GEAR PRESENT 0x91 (0xFF) and QUERY ACTUAL LEVEL 0xA0
    with a backward frame (start bit + 8 bits) `reply_te` half-bits after the forward frame."""

    def __init__(self, tx_net, rx_net, short, te, reply_te=16):
        super().__init__()
        self.tx, self.rx, self.short, self.te, self.reply_te = tx_net, rx_net, short, te, reply_te
        self.level, self.frames, self.errors, self.answers = 0, [], [], []
        self.prev, self.edges, self.start, self.rise = None, [], None, None
        self.out, self.out_at = [], None
        self.drive[rx_net] = 1

    def clock(self, lv, now):
        v = lv[self.tx]
        if self.prev is None:
            self.prev = v
            if v == 1:
                self.rise = now
        if v != self.prev:
            if v == 1 and self.start is None:
                self.rise = now
            if self.start is None and v == 0:
                if self.rise is not None and now - self.rise >= 2 * self.te:   # bus was idle
                    self.start, self.edges = now, [now]
            elif self.start is not None:
                self.edges.append(now)
            self.prev = v
        if self.start is not None and v == 1 and now - self.edges[-1] > 3 * self.te:
            self._frame(self.edges)
            self.start = None
        if self.out_at is not None and now >= self.out_at:
            if self.out:
                self.drive[self.rx] = self.out.pop(0)
            else:
                self.drive[self.rx], self.out_at = 1, None

    def _frame(self, edges):
        te = self.te
        for a, b in zip(edges, edges[1:]):
            d = b - a
            if not (0.9 * te <= d <= 1.1 * te or 1.8 * te <= d <= 2.2 * te):
                self.errors.append(("edge interval", d))
        t0, bits = edges[0], []
        level = lambda t: 1 if sum(1 for e in edges if e <= t) % 2 == 0 else 0
        for k in range(17):
            a, b = level(t0 + (2 * k + 0.5) * te), level(t0 + (2 * k + 1.5) * te)
            if (a, b) == (0, 1):
                bits.append(1)
            elif (a, b) == (1, 0):
                bits.append(0)
            else:
                self.errors.append(("bit", k))
                return
        if bits[0] != 1:
            self.errors.append(("start bit",))
            return
        a = sum(b << (7 - i) for i, b in enumerate(bits[1:9]))
        d = sum(b << (7 - i) for i, b in enumerate(bits[9:17]))
        self.frames.append((a, d))
        if not (a in (0xFE, 0xFF) or (a >> 7 == 0 and (a >> 1) & 0x3F == self.short)):
            return
        if a & 1 == 0:
            self.level = d
            return
        reply = None
        if d == 0x00:
            self.level = 0
        elif d == 0x05:
            self.level = 254
        elif d == 0x91:
            reply = 0xFF
        elif d == 0xA0:
            reply = self.level
        if reply is not None:
            self.answers.append(reply)
            chips = [0, 1]
            for i in range(8):
                chips += [0, 1] if (reply >> (7 - i)) & 1 else [1, 0]
            self.out = [c for c in chips for _ in range(te)]
            self.out_at = t0 + 34 * te + self.reply_te * te


class IrReceiver(Device):
    """IR receiver module plus NEC decoder, watching the LED drive pin. The carrier is
    present while rising edges keep coming within 1.5 nominal periods; every carrier period is
    measured (36-40 kHz required). From the bursts and spaces: leader 9 ms and space 4.5 ms
    (+-10 %), 32 bits LSB first by pulse distance (burst 562.5 us, space 562.5 / 1687.5 us,
    +-15 %), final burst. `time_scale` > 1: all times that many times shorter."""

    def __init__(self, net, clock_hz=60_000_000, time_scale=1):
        super().__init__()
        self.net = net
        self.clk = clock_hz / time_scale
        self.gap = 1.5 * self.clk / 38_000
        self.prev, self.rises, self.falls = 0, [], []
        self.marks = []                                   # (start, end) of bursts
        self.codes, self.errors, self.periods = [], [], []

    def clock(self, lv, now):
        v = lv[self.net]
        if v != self.prev:
            (self.rises if v else self.falls).append(now)
            self.prev = v
        if self.rises and now - self.rises[-1] > self.gap and self.falls and \
                self.falls[-1] >= self.rises[-1]:
            r = self.rises
            self.periods += [b - a for a, b in zip(r, r[1:])]
            half = self.falls[-1] - r[-1]
            self.marks.append((r[0], self.falls[-1] + half))
            self.rises, self.falls = [], []
            self._decode()

    def _decode(self):
        us = self.clk / 1e6
        ok = lambda d, nom, tol: abs(d - nom * us) <= tol * nom * us
        m = self.marks
        if len(m) < 34:
            return
        (ls, le), (s1, _) = m[0], m[1]
        if not (ok(le - ls, 9000, 0.1) and ok(s1 - le, 4500, 0.1)):
            self.errors.append(("leader", le - ls, s1 - le))
            self.marks = m[1:]
            return
        bits = []
        for (a, b), (c, _) in zip(m[1:33], m[2:34]):
            if not ok(b - a, 562.5, 0.15):
                self.errors.append(("burst", b - a))
            if ok(c - b, 562.5, 0.15):
                bits.append(0)
            elif ok(c - b, 1687.5, 0.15):
                bits.append(1)
            else:
                self.errors.append(("space", c - b))
                bits.append(None)
        w = sum((b or 0) << i for i, b in enumerate(bits))
        self.codes.append((w & 0xFF, (w >> 16) & 0xFF,
                           (w & 0xFF) ^ ((w >> 8) & 0xFF) == 0xFF and (w >> 16 & 0xFF) ^ (w >> 24) == 0xFF))
        self.marks = []

    def carrier_hz(self):
        return [self.clk / p for p in self.periods]


class NecRemote(Device):
    """An IR remote seen through a demodulating receiver module: drives the module's output
    (low while the carrier is present). `send(address, command)` sends a NEC frame, `repeat()`
    a repeat code. `time_scale` > 1: all times that many times shorter."""

    def __init__(self, net, clock_hz=60_000_000, time_scale=1, gap_ms=10):
        super().__init__()
        self.net, self.u = net, clock_hz / time_scale * 562.5e-6
        self.gap = round(clock_hz / time_scale * gap_ms / 1000)
        self.queue, self.cur, self.t = [], [], 0
        self.drive[net] = 1

    def _seg(self, units, level):
        return [(round(units * self.u), level)]

    def send(self, addr, cmd):
        w = (addr & 0xFF) | (~addr & 0xFF) << 8 | (cmd & 0xFF) << 16 | (~cmd & 0xFF) << 24
        s = self._seg(16, 0) + self._seg(8, 1)
        for i in range(32):
            s += self._seg(1, 0) + self._seg(3 if (w >> i) & 1 else 1, 1)
        s += self._seg(1, 0) + [(self.gap, 1)]
        self.queue.append(s)

    def repeat(self):
        self.queue.append(self._seg(16, 0) + self._seg(4, 1) + self._seg(1, 0) + [(self.gap, 1)])

    def busy(self):
        return bool(self.queue or self.cur)

    def clock(self, lv, now):
        if not self.cur:
            if not self.queue:
                self.drive[self.net] = 1
                return
            self.cur = list(self.queue.pop(0))
            self.t = 0
        n, level = self.cur[0]
        self.drive[self.net] = level
        self.t += 1
        if self.t >= n:
            self.cur.pop(0)
            self.t = 0


# ---------------- added 21 Dec 2026: far ends for MIDI, LIN, Modbus RTU, SMBus, I2S, MDIO,
# ---------------- Wiegand and DHT22. Each is written from the protocol's own description.

class SerialDevice(Device):
    """UART far end: a start bit, 8 data bits LSB first, `stop` stop bits (all must be high).
    Receives on net `rx`: bytes with the clock of their start edge go to `received`; a line
    held low for `break_bits` bit times or more goes to `breaks`; anything else to `errors`.
    Sends queued bytes on net `tx` (`send`)."""

    def __init__(self, rx=None, tx=None, bit=521, stop=1, break_bits=11):
        super().__init__()
        self.rx, self.tx, self.bit, self.stop, self.break_bits = rx, tx, bit, stop, break_bits
        self.received, self.breaks, self.errors = [], [], []
        self._prev, self._t0, self._samples, self._frame = None, 0, [], []
        self._in_break = None
        self._sched, self._out, self._tx_end = [], None, 0

    def send(self, data, at):
        """Queue bytes, the first starting at clock `at` (or after what is already queued).
        Returns the clock at which the last stop bit ends."""
        t = max(at, self._tx_end)
        for b in bytes(data):
            self._sched.append((round(t), 0))
            for k in range(8):
                self._sched.append((round(t + (k + 1) * self.bit), (b >> k) & 1))
            self._sched.append((round(t + 9 * self.bit), 1))
            t += (9 + self.stop) * self.bit
        self._tx_end = round(t)
        self._sched.append((self._tx_end, None))
        return self._tx_end

    def busy(self, now):
        return now < self._tx_end

    def on_byte(self, byte, now):
        pass

    def on_break(self, now):
        pass

    def clock(self, lv, now):
        while self._sched and self._sched[0][0] <= now:
            self._out = self._sched.pop(0)[1]
        if self.tx is not None:
            self.drive[self.tx] = self._out
        if self.rx is None:
            return
        v = lv[self.rx]
        if self._prev is None:
            self._prev = v
            return
        if self._in_break is not None:
            if v == 1:
                length = now - self._in_break
                self._in_break = None
                if length >= self.break_bits * self.bit:
                    self.breaks.append((now - length, length))
                    self.on_break(now)
                else:
                    self.errors.append(("framing", now - length))
        elif self._samples:
            if now >= self._samples[0]:
                self._samples.pop(0)
                self._frame.append(v)
                if not self._samples:
                    self._frame_done(now)
        elif self._prev == 1 and v == 0:
            self._t0 = now
            self._samples = [round(now + (k + 0.5) * self.bit) for k in range(9 + self.stop)]
            self._frame = []
        self._prev = v

    def _frame_done(self, now):
        start, bits, stops = self._frame[0], self._frame[1:9], self._frame[9:]
        if start != 0:
            self.errors.append(("glitch", self._t0))
        elif all(stops):
            byte = sum(b << i for i, b in enumerate(bits))
            self.received.append((byte, self._t0))
            self.on_byte(byte, now)
        elif not any(bits) and not any(stops):
            self._in_break = self._t0                   # still low: a break, or a broken frame
        else:
            self.errors.append(("framing", self._t0))

    def data(self):
        return bytes(b for b, _ in self.received)


def lin_pid_ref(ident):
    """LIN protected identifier, bit by bit: P0 = ID0^ID1^ID2^ID4, P1 = not(ID1^ID3^ID4^ID5)."""
    b = [(ident >> i) & 1 for i in range(6)]
    return ident | (b[0] ^ b[1] ^ b[2] ^ b[4]) << 6 | (1 - (b[1] ^ b[3] ^ b[4] ^ b[5])) << 7


def lin_checksum_ref(data, pid=None):
    """LIN checksum: 8-bit sum with the carry added back in, inverted. The enhanced checksum
    (LIN 2.x) also covers the protected identifier; the classic one covers the data only."""
    s = 0
    for v in ([pid] if pid is not None else []) + list(data):
        s += v
        if s > 255:
            s -= 255
    return 255 - s


class LinSlave(SerialDevice):
    """A LIN slave node on the single bus wire. After a break (>= 11 bit times low), the sync
    byte 0x55 and a protected identifier with correct parity, it answers the IDs in `publish`
    with their data and checksum, and collects the data of the IDs in `subscribe` (id ->
    number of data bytes) into `frames` as (id, data, checksum_ok)."""

    def __init__(self, bus, bit, publish=None, subscribe=None, enhanced=True, space_bits=2):
        super().__init__(rx=bus, tx=bus, bit=bit, stop=1, break_bits=11)
        self.publish, self.subscribe = dict(publish or {}), dict(subscribe or {})
        self.enhanced, self.space = enhanced, space_bits
        self.headers, self.frames = [], []
        self._state, self._buf, self._pid, self._mute = "idle", [], 0, 0

    def on_break(self, now):
        self._state = "sync"

    def on_byte(self, byte, now):
        if now < self._mute:                            # our own answer, heard on the bus
            return
        if self._state == "sync":
            self._state = "pid" if byte == 0x55 else "idle"
            if byte != 0x55:
                self.errors.append(("sync", byte))
        elif self._state == "pid":
            ident = byte & 0x3F
            self._state = "idle"
            if lin_pid_ref(ident) != byte:
                self.errors.append(("parity", byte))
                return
            self.headers.append(ident)
            if ident in self.publish:
                data = bytes(self.publish[ident])
                ck = lin_checksum_ref(data, byte if self.enhanced else None)
                self._mute = self.send(data + bytes([ck]), now + self.space * self.bit) + self.bit
            elif ident in self.subscribe:
                self._state, self._buf, self._pid = "data", [], byte
        elif self._state == "data":
            self._buf.append(byte)
            n = self.subscribe[self._pid & 0x3F]
            if len(self._buf) == n + 1:
                data, ck = bytes(self._buf[:n]), self._buf[n]
                ok = ck == lin_checksum_ref(data, self._pid if self.enhanced else None)
                self.frames.append((self._pid & 0x3F, data, ok))
                self._state = "idle"


def crc16_modbus_ref(data):
    """Modbus CRC-16, bit by bit: reflected polynomial 0xA001, start 0xFFFF."""
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


class ModbusSlave(SerialDevice):
    """Modbus RTU server (8N2). A frame ends after 3.5 character times of silence. Frames with
    a wrong CRC are counted and not answered. Answers function 3 (read holding registers) and
    6 (write single register) for its own address; any other function gets exception 1."""

    def __init__(self, rx, tx, bit, addr=1, registers=None):
        super().__init__(rx=rx, tx=tx, bit=bit, stop=2)
        self.addr, self.reg = addr, dict(registers or {})
        self.requests, self.bad_crc = [], 0
        self._buf, self._last = [], 0

    def on_byte(self, byte, now):
        self._buf.append(byte)
        self._last = now                                # middle of the first stop bit

    def clock(self, lv, now):
        super().clock(lv, now)
        if self._buf and now - self._last >= (1.5 + 3.5 * 11) * self.bit:
            frame, self._buf = bytes(self._buf), []
            if len(frame) < 4 or crc16_modbus_ref(frame[:-2]) != frame[-2] | frame[-1] << 8:
                self.bad_crc += 1
                return
            self.requests.append(frame[:-2])
            if frame[0] != self.addr:
                return
            fn = frame[1]
            if fn == 3 and len(frame) == 8:
                first, count = frame[2] << 8 | frame[3], frame[4] << 8 | frame[5]
                body = bytes([self.addr, 3, 2 * count])
                for r in range(first, first + count):
                    v = self.reg.get(r, 0)
                    body += bytes([v >> 8, v & 0xFF])
            elif fn == 6 and len(frame) == 8:
                self.reg[frame[2] << 8 | frame[3]] = frame[4] << 8 | frame[5]
                body = frame[:-2]
            else:
                body = bytes([self.addr, fn | 0x80, 1])
            crc = crc16_modbus_ref(body)
            self.send(body + bytes([crc & 0xFF, crc >> 8]), now + self.bit)


def crc8_smbus_ref(data):
    """SMBus packet error code: CRC-8, polynomial x^8 + x^2 + x + 1, start 0, MSB first."""
    crc = 0
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    return crc


class SmbusDevice(I2cDevice):
    """SMBus device with packet error checking. The PEC covers every byte of the message,
    both address bytes included. Reads: `read_len` data bytes from the register file, then the
    PEC. Writes: the last byte is the PEC and is checked (`pec_ok`, one entry per write)."""

    def __init__(self, sda, scl, addr, mem=None, read_len=1):
        super().__init__(sda, scl, addr, mem=mem)
        self.read_len, self.pec_ok = read_len, []

    def _message(self):
        """(written or address bytes and read bytes so far, number read) since the last STOP."""
        last = max((i for i, e in enumerate(self.log) if e == "stop"), default=-1)
        ev = [e for e in self.log[last + 1:] if isinstance(e, tuple)]
        return [e[1] for e in ev], sum(1 for e in ev if e[0] == "r")

    def _next_read(self):
        msg, nread = self._message()
        if nread < self.read_len:
            return super()._next_read()
        return crc8_smbus_ref(msg)

    def clock(self, lv, now):
        n = len(self.log)
        super().clock(lv, now)
        if len(self.log) > n and self.log[-1] == "stop":
            prev = max((i for i, e in enumerate(self.log[:-1]) if e == "stop"), default=-1)
            ev = [e for e in self.log[prev + 1:-1] if isinstance(e, tuple)]
            if ev and all(e[0] == "w" for e in ev) and len(ev) >= 4:
                self.pec_ok.append(crc8_smbus_ref([e[1] for e in ev]) == 0)


class I2sReceiver(Device):
    """I2S receiver (a DAC's input): samples SD and WS on rising BCLK. The first bit of a word
    is the one sampled one BCLK after WS changed; words are `bits` long, MSB first; WS low is
    the left channel. `halves` lists the length of every BCLK half period."""

    def __init__(self, bclk, ws, sd, bits=32):
        super().__init__()
        self.bclk, self.ws, self.sd, self.bits = bclk, ws, sd, bits
        self.left, self.right, self.halves, self.errors = [], [], [], []
        self._p, self._edge, self._ws1, self._ws2 = None, None, None, None
        self._ch, self._word, self._n = None, 0, 0

    def clock(self, lv, now):
        b = lv[self.bclk]
        if self._p is None:
            self._p = b
            return
        if b == self._p:
            return
        if self._edge is not None:
            self.halves.append(now - self._edge)
        self._edge, self._p = now, b
        if b == 0:
            return
        ws, sd = lv[self.ws], lv[self.sd]
        if self._ws1 is not None and self._ws2 is not None and self._ws1 != self._ws2:
            if self._ch is not None:                    # the word that just ended
                if self._n == self.bits:
                    (self.right if self._ch else self.left).append(self._word)
                else:
                    self.errors.append(("length", self._n))
            self._ch, self._word, self._n = self._ws1, 0, 0
        if self._ch is not None:
            self._word, self._n = self._word << 1 | sd, self._n + 1
        self._ws2, self._ws1 = self._ws1, ws


class MdioPhy(Device):
    """Ethernet PHY management port (IEEE 802.3 clause 22). After 32 or more ones and the
    start bits 01 it reads the opcode, PHY address and register. For a read of its own address
    it drives the second turnaround bit low and then 16 data bits, each from just after one
    rising MDC edge until the next. For a write it stores the 16 bits. `log`: ("r" | "w",
    register, value)."""

    def __init__(self, mdc, mdio, addr, regs=None):
        super().__init__()
        self.mdc, self.mdio, self.addr = mdc, mdio, addr
        self.regs, self.log = dict(regs or {}), []
        self._p, self._ones, self._sh, self._out = None, 0, None, None
        self._read, self._data = False, 0

    @staticmethod
    def _num(bits):
        v = 0
        for b in bits:
            v = v << 1 | b
        return v

    def clock(self, lv, now):
        c = lv[self.mdc]
        if self._p is None:
            self._p = c
            return
        if c == 1 and self._p == 0:
            d = lv[self.mdio]
            if self._sh is None:                        # idle: count the preamble
                if d:
                    self._ones += 1
                else:
                    if self._ones >= 32:
                        self._sh = [0]
                    self._ones = 0
            else:
                self._sh.append(d)
                n = len(self._sh)
                if n == 2 and d != 1:
                    self._sh = None                     # not a clause 22 start
                elif n == 15:                           # opcode, addresses and one turnaround bit in
                    mine = self._num(self._sh[4:9]) == self.addr
                    self._read = mine and self._sh[2:4] == [1, 0]
                    if self._read:
                        self._data = self.regs.get(self._num(self._sh[9:14]), 0xFFFF)
                        self._out = 0                   # second turnaround bit
                elif 16 <= n <= 31 and self._read:
                    self._out = None if (self._data >> (31 - n)) & 1 else 0
                elif n == 32:
                    reg = self._num(self._sh[9:14])
                    if self._read:
                        self.log.append(("r", reg, self._data))
                    elif self._num(self._sh[4:9]) == self.addr and self._sh[2:4] == [0, 1]:
                        self.regs[reg] = self._num(self._sh[16:32])
                        self.log.append(("w", reg, self.regs[reg]))
                    self._out, self._sh, self._read = None, None, False
        self._p = c
        self.drive[self.mdio] = self._out


class WiegandController(Device):
    """The receiving end of a Wiegand link (a door controller): a low pulse on D0 is a 0, on
    D1 a 1. Checks every pulse width (20-100 us), the time between pulses (>= 200 us) and
    that the two lines are never low together. `scale` divides the times (tests only)."""

    def __init__(self, d0, d1, clock_hz=60_000_000, scale=1):
        super().__init__()
        us = clock_hz / 1e6 / scale
        self.d0, self.d1 = d0, d1
        self.wmin, self.wmax, self.gmin = 20 * us, 100 * us, 200 * us
        self.bits, self.errors = [], []
        self._p, self._fall, self._which, self._end = None, 0, None, None

    def clock(self, lv, now):
        cur = (lv[self.d0], lv[self.d1])
        if self._p is None:
            if cur == (1, 1):                           # wait until both lines are idle
                self._p = cur
            return
        if cur == (0, 0):
            self.errors.append(("both low", now))
        for i in (0, 1):
            if self._p[i] == 1 and cur[i] == 0:
                if self._end is not None and now - self._end < self.gmin:
                    self.errors.append(("gap", now - self._end))
                self._fall, self._which = now, i
            elif self._p[i] == 0 and cur[i] == 1 and self._which == i:
                if not self.wmin <= now - self._fall <= self.wmax:
                    self.errors.append(("width", now - self._fall))
                self.bits.append(i)
                self._end, self._which = now, None
        self._p = cur

    def code26(self):
        """(facility code, card number, parity ok) from the last 26 bits: bit 1 makes bits
        1-13 even, bit 26 makes bits 14-26 odd."""
        b = self.bits[-26:]
        ok = len(b) == 26 and sum(b[:13]) % 2 == 0 and sum(b[13:]) % 2 == 1
        num = lambda bits: sum(v << (len(bits) - 1 - i) for i, v in enumerate(bits))
        return num(b[1:9]), num(b[9:25]), ok


class Dht22Sensor(Device):
    """DHT22 / AM2302 on its single wire (pull-up). After the host holds the line low for at
    least 0.8 ms and lets go, the sensor waits 30 us, answers 80 us low and 80 us high, then
    sends 40 bits MSB first: each 50 us low, then 26 us high for a 0 or 70 us high for a 1,
    and a last 50 us low. Data: humidity x 10, temperature x 10 (bit 15 = negative), and the
    low byte of the sum of those four bytes. `scale` divides the times (tests only)."""

    def __init__(self, net, humidity=65.2, temp_c=-10.1, clock_hz=60_000_000, scale=1):
        super().__init__()
        self.net, self.us = net, clock_hz / 1e6 / scale
        h, t = round(humidity * 10), round(abs(temp_c) * 10) | (0x8000 if temp_c < 0 else 0)
        b = [h >> 8, h & 0xFF, t >> 8, t & 0xFF]
        self.frame = bytes(b + [sum(b) & 0xFF])
        self.starts = []                               # length of each start pulse, in clocks
        self._p, self._fall, self._sched, self._out = None, None, [], None

    def clock(self, lv, now):
        while self._sched and self._sched[0][0] <= now:
            self._out = self._sched.pop(0)[1]
        v = lv[self.net]
        if self._p is not None and not self._sched and self._out is None:
            if self._p == 1 and v == 0:
                self._fall = now
            elif self._p == 0 and v == 1 and self._fall is not None:
                low, self._fall = now - self._fall, None
                if low >= 800 * self.us:
                    self.starts.append(low)
                    t = now + 30 * self.us
                    ev = [(t, 0), (t + 80 * self.us, None)]
                    t += 160 * self.us
                    for byte in self.frame:
                        for k in range(7, -1, -1):
                            ev += [(t, 0), (t + 50 * self.us, None)]
                            t += (50 + (70 if (byte >> k) & 1 else 26)) * self.us
                    ev += [(t, 0), (t + 50 * self.us, None)]
                    self._sched = [(round(a), b) for a, b in ev]
        self._p = v
        self.drive[self.net] = self._out


class Bounce(Device):
    """A slow open-drain edge as a real input sees it: `at` clocks after the net rises it reads low
    again for one clock. Seen on SCL on the FPGA with 4.7 kOhm pull-ups, 2 or 3 clocks after the rise."""

    def __init__(self, net, at):
        super().__init__()
        self.net, self.at, self.low, self.left = net, at, 0, 0
        self.drive = {net: None}

    def clock(self, lv, now):
        if lv[self.net]:
            if self.low > 2:                        # a real rise, not the end of our own dip
                self.left = self.at
            self.low = 0
        else:
            self.low += 1
        self.drive[self.net] = 0 if self.left == 1 else None
        self.left = max(self.left - 1, 0)


class I2cHostDevice(Device):
    """An outside I2C host (controller) on an open-drain bus: runs the transactions queued with
    `run(ops)` and never looks at what the chip is. ops: ("start",), ("w", byte), ("r", nack),
    ("stop",). Bits change in the middle of SCL low and are sampled in the middle of SCL high.
    `results` collects one list per transaction: True/False for each written byte (acknowledged
    or not), the value of each byte read."""

    def __init__(self, sda, scl, half):
        super().__init__()
        self.sda, self.scl, self.half = sda, scl, half
        self.queue, self.results = [], []
        self._ev, self._t, self._cur, self._bits = [], 0, None, []
        self.drive = {sda: None, scl: None}

    def run(self, ops):
        self.queue.append(list(ops))

    def busy(self):
        return bool(self.queue) or bool(self._ev)

    def _plan(self, ops):
        h, q, t, ev = self.half, self.half // 2, self.half, []
        for op in ops:
            if op[0] == "start":                    # SDA high, SCL high, SDA falls, SCL falls
                ev += [(t + q, "sda", None), (t + h, "scl", None), (t + 2 * h, "sda", 0),
                       (t + 3 * h, "scl", 0)]
                t += 3 * h
            elif op[0] == "stop":
                ev += [(t + q, "sda", 0), (t + h, "scl", None), (t + 2 * h, "sda", None)]
                t += 4 * h
            else:
                w = op[0] == "w"
                bits = _bits_msb(op[1], 8) + [1] if w else [1] * 8 + [op[1]]
                for k, b in enumerate(bits):
                    ev += [(t + q, "sda", None if b else 0), (t + h, "scl", None),
                           (t + h + q, "sample", (op[0], k)), (t + 2 * h, "scl", 0)]
                    t += 2 * h
        return ev

    def clock(self, lv, now):
        if not self._ev:
            if not self.queue:
                return
            self._ev, self._t, self._cur = self._plan(self.queue.pop(0)), 0, []
            self.results.append(self._cur)
        while self._ev and self._ev[0][0] <= self._t:
            _, kind, v = self._ev.pop(0)
            if kind == "sample":
                op, k = v
                self._bits = ([] if k == 0 else self._bits) + [lv[self.sda]]
                if k == 8:
                    self._cur.append(self._bits[8] == 0 if op == "w"
                                     else int("".join(map(str, self._bits[:8])), 2))
            else:
                self.drive[getattr(self, kind)] = v
        self._t += 1


class MemoryPart:
    """What an I2C memory does, without the wires: 256 bytes, one address byte, a write page.
    Subclasses in BUGGY_PARTS each break one rule. Used on the wire by I2cPart, and on its own as
    the outside judge of a shrunk case (`replay`)."""

    def __init__(self, page=256):
        self.page, self.mem, self.ptr = page, [0xFF] * 256, 0
        self.first = False

    def start(self, read):
        self.first = not read

    def stop(self):
        pass

    def write(self, byte):
        if self.first:
            self.ptr, self.first = byte, False
        else:
            self.store(byte)
            self.ptr = self.ptr & -self.page & 255 | (self.ptr + 1) % self.page

    def store(self, byte):
        self.mem[self.ptr] = byte

    def read(self):
        v = self.mem[self.ptr]
        self.ptr = (self.ptr + 1) & 255
        return v

    def replay(self, steps):
        """Run steps as BugHunter.step gives them. Returns (address, byte) for every byte read."""
        out = []
        for s in steps:
            if s[0] != "read on":
                self.start(False)
                self.write(s[1])
            if s[0] == "write":
                for b in s[2]:
                    self.write(b)
            else:
                self.start(True)
                out += [(self.ptr, self.read()) for _ in range(s[-1])]
            self.stop()
        return out


class SmallPage(MemoryPart):
    """Sold as a part without a page limit, but writes wrap inside 8 bytes."""

    def __init__(self, page=256):
        super().__init__(8)


class LostAfterReadOn(MemoryPart):
    """A write right after a read without an address is lost."""
    addressed = read_on = lose = False

    def start(self, read):
        if read:
            self.read_on = not self.addressed
        else:
            self.lose, self.read_on, self.addressed = self.read_on, False, True
        super().start(read)

    def stop(self):
        self.addressed = False

    def store(self, byte):
        if not self.lose:
            super().store(byte)


class StuckPointer(MemoryPart):
    """The pointer does not advance after the third byte of one read."""
    n = 0

    def start(self, read):
        super().start(read)
        self.n = 0

    def read(self):
        v = self.mem[self.ptr]
        self.n += 1
        if self.n != 3:
            self.ptr = (self.ptr + 1) & 255
        return v


class FifthWrite(MemoryPart):
    """Every fifth write in a row, with no read in between, stores nothing."""
    row = 0

    def start(self, read):
        super().start(read)
        self.row = 0 if read else self.row
        self.counted = False

    def store(self, byte):
        if not self.counted:
            self.row, self.counted = self.row + 1, True
        if self.row % 5:
            super().store(byte)


class WeakBit(MemoryPart):
    """Bit 6 of address 9 reads 0 when the byte before it holds bit 6 = 1."""

    def read(self):
        a, v = self.ptr, super().read()
        return v & 0xBF if a == 9 and self.mem[8] & 0x40 else v


BUGGY_PARTS = (SmallPage, LostAfterReadOn, StuckPointer, FifthWrite, WeakBit)


def wrong(cls, steps, page=256):
    """(right, wrong) for each wrong byte when the steps are played over and over, as the chip does:
    second round, only addresses 0-15 count, a round ends with the first step that reads wrong."""
    good, bad = MemoryPart(page), cls(page)
    for _ in range(2):
        for s in steps:
            pairs = zip(good.replay([s]), bad.replay([s]))
            found = [(g, f) for (a, g), (_, f) in pairs if a < 16 and g != f]
            if found:
                break
    return found


class I2cPart(Device):
    """Puts a MemoryPart on the wires. `busy` = clocks after a write during which it refuses its
    address, as an EEPROM does while it programs."""

    def __init__(self, sda, scl, addr, part, busy=0):
        super().__init__()
        self.sda, self.scl, self.addr, self.part, self.busy = sda, scl, addr, part, busy
        self.starts = self.refused = 0
        self._prev, self._mode, self._n, self._shift, self._out = (1, 1), None, 0, 0, None
        self._free_at, self._wrote = 0, 0

    def clock(self, lv, now):
        sda, scl = lv[self.sda], lv[self.scl]
        psda, pscl = self._prev
        self._prev = (sda, scl)
        if scl and pscl and sda != psda:
            if self._wrote > 1 and sda:                          # STOP after data was written
                self._free_at = now + self.busy
            if sda and self._mode:
                self.part.stop()
            self.starts += not sda
            self._mode, self._n, self._shift, self._out = None if sda else "addr", 0, 0, None
            self._wrote = 0
        elif scl and not pscl:                                   # rising: sample
            self._n += 1
            if self._n <= 8 and self._mode in ("addr", "write"):
                self._shift = self._shift << 1 & 0xFF | sda
            elif self._n == 9 and self._mode == "read" and sda:
                self._mode = "done"                              # the host's NACK
        elif pscl and not scl and self._mode:                    # falling: drive
            self._fall(now)
        self.drive[self.sda] = self._out

    def _fall(self, now):
        if self._n == 9:
            self._n = 0
            self._out = None
            if self._mode == "first read":
                self._mode = "read"
            if self._mode == "read":
                self._shift = self.part.read()
        if self._n == 8:
            self._out = None
            if self._mode == "addr":
                if self._shift >> 1 != self.addr or now < self._free_at:
                    self.refused += 1
                    self._mode = None
                    return
                read = self._shift & 1
                self.part.start(bool(read))
                self._mode, self._out = "first read" if read else "write", 0
            elif self._mode == "write":
                self.part.write(self._shift)
                self._wrote += 1
                self._out = 0
        elif self._mode == "read":
            self._out = None if self._shift >> (7 - self._n) & 1 else 0
