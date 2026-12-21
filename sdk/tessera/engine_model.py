"""Cycle-accurate golden model of one Tessera engine (ISA v1, docs/isa.md).

This model is the specification. `test/test_lockstep.py` runs it next to the RTL
and compares the full architectural state every clock. It mirrors, block for block:
src/engine.v, src/linecoder.v, src/crc_unit.v and src/fifo.v.

Usage:
    eng = EngineModel(aw=8)
    eng.mem[i] = word                       # program memory
    eng.step(inputs)                        # one clock; inputs is an EngineInputs
"""

from dataclasses import dataclass, field

M32 = 0xFFFFFFFF
M24 = 0xFFFFFF

OP_JMP, OP_WAIT, OP_WAITT, OP_IN, OP_OUT, OP_PUSH, OP_PULL = range(7)
OP_MOV, OP_SET, OP_ALU, OP_STAMP, OP_CRC, OP_LC, OP_EVT, OP_LD, OP_ST = range(7, 16)


def shl24(v, s):
    """Pin groups do not wrap (RTL shl24): bits shifted past pin 23 are dropped."""
    return ((v & M24) << s) & M24


def shr24(v, s):
    return (v & M24) >> s


def mask24(c):
    return M24 if c >= 24 else (1 << c) - 1


def rev32(v):
    return int(f"{v & M32:032b}"[::-1], 2)


def thresh(v):
    return 32 if v == 0 or v > 32 else v


def bit(v, i):
    return (v >> i) & 1


RX_FIFO_DEPTH = 16   # words, engine 0; must match RXF_AW0 in src/tt_um_tessera_het.v (TX FIFO: 2)
RX_FIFO_DEPTH_OTHERS = 4   # engines 1 and 2 (RXF_AWN), since 21 Dec 2026


# ---------------------------------------------------------------- FIFO
class Fifo:
    def __init__(self, depth=2):
        self.depth = depth
        self.mem = [0] * depth
        self.rptr = self.wptr = self.count = 0

    @property
    def full(self):
        return self.count == self.depth

    @property
    def empty(self):
        return self.count == 0

    @property
    def dout(self):
        return self.mem[self.rptr]

    def clock(self, push, din, pop, clr=0):
        if clr:                              # flush: empty, any push or pop this clock ignored
            self.rptr = self.wptr = self.count = 0
            return
        do_push = push and not self.full
        do_pop = pop and not self.empty
        if do_push:
            self.mem[self.wptr] = din & M32
            self.wptr = (self.wptr + 1) % self.depth
        if do_pop:
            self.rptr = (self.rptr + 1) % self.depth
        self.count += int(do_push) - int(do_pop)


# ---------------------------------------------------------------- CRC
class Crc:
    def __init__(self):
        self.crc = self.sbuf = self.cnt = 0

    def busy(self):
        return self.cnt != 0

    def result(self, cfg, xorout):
        wm1 = cfg & 31
        mask = M32 >> (31 - wm1)
        refl = rev32(self.crc) >> (31 - wm1)
        return ((refl if bit(cfg, 5) else self.crc) ^ xorout) & mask

    def clock(self, poly, init, cfg, init_p, use_tap, tap_valid, tap_bit, load, ldata, ln):
        wm1 = cfg & 31
        mask = M32 >> (31 - wm1)
        feed = tap_valid if use_tap else self.cnt != 0
        bv = tap_bit if use_tap else self.sbuf & 1
        fb = bit(self.crc, wm1) ^ bv
        shl = (self.crc << 1) & mask
        nx = (shl ^ (poly & mask)) if fb else shl
        if init_p:
            self.crc = init & mask
            self.cnt = 0
            return
        if feed:
            self.crc = nx
        if not use_tap and self.cnt != 0:
            self.sbuf >>= 1
            self.cnt -= 1
        elif load and self.cnt == 0:
            self.sbuf = ldata & M32
            self.cnt = ln


# ---------------------------------------------------------------- line coder
class LineCoder:
    def __init__(self):
        self.sbuf = self.cnt = self.divc = self.chip = 0
        self.in_sym = self.entry = self.prev_bit = self.run = self.last = 0
        self.stuff_pend = self.stuff_bit = self.line = 0
        self.tap_valid = self.tap_bit = 0

    def can_push(self, pn):
        return self.cnt + pn <= 32

    def idle(self):
        return int(not self.in_sym and self.cnt == 0 and not self.stuff_pend)

    def clock(self, en, flush, cfg, div, push, pdata, pn):
        table, kmax = cfg & 0xFFFF, (cfg >> 16) & 3
        toggle, idle_lvl = bit(cfg, 18), bit(cfg, 19)
        stuff_n, stuff_mode = (cfg >> 27) & 15, bit(cfg, 31)
        can_push = self.can_push(pn)
        boundary = self.divc == 0 or not self.in_sym
        sym_start = (not self.in_sym) or self.chip == kmax
        have_bit = self.stuff_pend or self.cnt != 0
        nbit = self.stuff_bit if self.stuff_pend else self.sbuf & 1
        nentry = (table >> (4 * (self.prev_bit * 2 + nbit))) & 15
        reload = 0 if div == 0 else (div - 1) & 0xFFFF
        run_nx, stuff_now = self.run, 0
        if stuff_n:
            if not stuff_mode:
                run_nx = (self.run + 1) & 15 if nbit else 0
            else:
                run_nx = (self.run + 1) & 15 if nbit == self.last else 1
            stuff_now = int(run_nx == stuff_n)

        self.tap_valid = 0
        if flush:
            self.sbuf = self.cnt = self.divc = self.chip = self.in_sym = 0
            self.prev_bit = self.run = self.last = self.stuff_pend = 0
            self.line = idle_lvl
            return
        consume = False
        if en and boundary:
            self.divc = reload
            if sym_start:
                if have_bit:
                    consume = not self.stuff_pend
                    self.in_sym, self.chip, self.entry = 1, 0, nentry
                    self.prev_bit = self.last = nbit
                    self.run = (run_nx if stuff_mode else 0) if stuff_now else run_nx
                    self.line = (self.line ^ (nentry & 1)) if toggle else nentry & 1
                    if self.stuff_pend:
                        self.stuff_pend = stuff_now
                        self.stuff_bit = (1 - nbit) & stuff_mode
                    else:
                        self.tap_valid, self.tap_bit = 1, nbit
                        self.stuff_pend = stuff_now
                        self.stuff_bit = (1 - nbit) if stuff_mode else 0
                else:
                    self.in_sym, self.divc = 0, 0
                    if not toggle:
                        self.line = idle_lvl
            else:
                self.chip = (self.chip + 1) & 3
                c = bit(self.entry, self.chip)
                self.line = (self.line ^ c) if toggle else c
        elif en:
            self.divc = (self.divc - 1) & 0xFFFF
        else:
            self.in_sym, self.divc = 0, 0
            if not toggle:
                self.line = idle_lvl
        b, c = self.sbuf, self.cnt
        if consume:
            b >>= 1
            c -= 1
        if push and can_push:
            pmask = M32 >> (32 - pn)
            b = (b | ((pdata & pmask) << c)) & M32
            c += pn
        self.sbuf, self.cnt = b, c


# ---------------------------------------------------------------- line decoder
class LineDec:
    def __init__(self):
        self.rbuf = self.rcnt = self.active = self.eof = self.err = 0
        self.tap_valid = self.tap_bit = self.prev_in = self.ph = self.quiet = 0
        self.ci = self.chips = self.lvl = self.prev_bit = self.run = self.last = 0
        self.skip_next = 0

    def clock(self, en, clr, lccfg, div, rxcfg, din, take, tn):
        table, kmax, toggle = lccfg & 0xFFFF, (lccfg >> 16) & 3, bit(lccfg, 18)
        stuff_n, stuff_mode = (lccfg >> 27) & 15, bit(lccfg, 31)
        align, inv = bit(rxcfg, 5), bit(rxcfg, 11)
        eof_n = 16 if (rxcfg >> 6) & 15 == 0 else (rxcfg >> 6) & 15
        period = div if div else 1
        half = period >> 1
        d = din ^ inv
        edge = d ^ self.prev_in
        ph_inc = 0 if ((self.ph + 1) & 0xFFFF) == period else (self.ph + 1) & 0xFFFF
        ph_cur = 0 if edge else ph_inc
        sample = self.active and ph_cur == half
        sym_done = sample and self.ci == kmax
        chips_now = (self.chips & ~(1 << self.ci) & 15) | (d << self.ci)
        prev_chip = ((chips_now << 1) | self.lvl) & 15
        pat_raw = (chips_now ^ prev_chip) if toggle else chips_now
        kmask = ((2 << kmax) - 1) & 15
        pat = pat_raw & kmask
        e0 = (table >> (4 * (self.prev_bit * 2))) & 15 & kmask
        e1 = (table >> (4 * (self.prev_bit * 2 + 1))) & 15 & kmask
        m0, m1 = pat == e0, pat == e1
        dbit, violation = int(m1), m0 == m1
        run_nx, is_stuff, stuff_bad, skip_nx, last_nx = self.run, 0, 0, 0, self.last
        if stuff_n:
            if self.skip_next:
                is_stuff = 1
                stuff_bad = (dbit == self.last) if stuff_mode else dbit
                run_nx = 1 if stuff_mode else 0
                last_nx = dbit
            elif not stuff_mode:
                run_nx = (self.run + 1) & 15 if dbit else 0
                if run_nx == stuff_n:
                    skip_nx, run_nx = 1, 0
            else:
                run_nx = (self.run + 1) & 15 if dbit == self.last else 1
                last_nx = dbit
                if run_nx == stuff_n:
                    skip_nx = 1
        tk = min(tn, self.rcnt)

        self.tap_valid = 0
        if clr:
            self.rbuf = self.rcnt = self.active = self.eof = self.err = 0
            self.prev_in, self.ph, self.quiet, self.ci, self.chips = d, 0, 0, 0, 0
            return
        old_prev_in = self.prev_in
        self.prev_in = d
        b, c = self.rbuf, self.rcnt
        if take:
            b >>= tk
            c -= tk
        if not en:
            self.active = 0
        elif not self.active:
            if edge:
                self.active, self.eof, self.ph, self.quiet = 1, 0, 0, 0
                self.ci = align if kmax != 0 else 0
                self.chips, self.lvl = old_prev_in, old_prev_in
                self.prev_bit = self.run = self.last = self.skip_next = 0
        else:
            quiet_old = self.quiet
            self.ph = ph_cur
            if edge:
                self.quiet = 0
            elif ph_cur == 0:
                self.quiet = (quiet_old + 1) & 31
            if not edge and ph_cur == 0 and ((quiet_old + 1) & 31) >= eof_n:
                self.active, self.eof = 0, 1
            if sample:
                self.chips = chips_now
                self.ci = 0 if sym_done else (self.ci + 1) & 3
            if sym_done:
                self.lvl = bit(chips_now, kmax)
                self.prev_bit, self.run, self.last, self.skip_next = dbit, run_nx, last_nx, skip_nx
                if violation or stuff_bad:
                    self.err = 1
                if not is_stuff:
                    self.tap_valid, self.tap_bit = 1, dbit
                    if c != 32:
                        b |= dbit << c
                        c += 1
                    else:
                        self.err = 1
        self.rbuf, self.rcnt = b & M32, c


# ---------------------------------------------------------------- engine
@dataclass
class EngineInputs:
    enable: int = 0
    restart: int = 0
    flush: int = 0
    imem_wr: int = 0                          # host writes this engine's memory
    host_wr: int = 0                          # host writes its memory or configuration
    imem_waddr: int = 0
    imem_wdata: int = 0
    now: int = 0
    pins_in: int = 0
    evt_in: int = 0
    cfg: dict = field(default_factory=dict)   # pin side shift lc lcdiv cpoly cinit ccfg cxor
    tx_push: int = 0
    tx_wdata: int = 0
    rx_pop: int = 0


class EngineModel:
    STATE = ("fpc", "fv", "ir_pc", "ir_v", "ir", "ir_widx", "ir_wzero", "dcnt", "x", "y", "isr", "osr", "t", "stamp", "isr_cnt",
             "osr_cnt", "pout", "poe", "lc_en", "rx_en", "stalled", "rx_drop",
             "ld_b", "ld_c", "ld_dst", "ld_byte", "ld_sel")

    def __init__(self, aw=8, rx_depth=RX_FIFO_DEPTH):
        self.aw = aw
        self.rx_depth = rx_depth
        self.mem = [0] * (1 << aw)
        self.written = set()                 # addresses the host has written (others read as X on silicon)
        self.instr = 0                       # memory output (synchronous read of fpc)
        self.fpc = self.fv = self.dcnt = 0
        self.ir, self.ir_pc, self.ir_v = 0, 0, 0   # instruction register (pipeline, 16 Dec 2026)
        self.ir_widx = self.ir_wzero = 0     # WAIT gpio/pin index, computed when IR loads
        self.x = self.y = self.isr = self.osr = self.t = self.stamp = 0
        self.isr_cnt, self.osr_cnt = 0, 32
        self.pout = self.poe = self.lc_en = self.rx_en = self.edge_prev = self.stalled = 0
        self.rx_drop = 0                     # sticky: a non-blocking PUSH lost its word (STATUS[28])
        self.ld_b = self.ld_c = self.ld_dst = self.ld_byte = self.ld_sel = 0   # ld in flight
        self.st_cfg = None                   # (register offset, value) written by `st cfg.NAME`
        self.rx = LineDec()
        self.evt_set = self.evt_clr = 0
        self.txf, self.rxf = Fifo(2), Fifo(self.rx_depth)
        self.crc, self.lc = Crc(), LineCoder()

    # outputs (combinational from state)
    def pins(self, cfg):
        lc = cfg["lc"]
        lc_pin, lc_diff = (lc >> 21) & 31, bit(lc, 20)
        lc_pin2 = 0 if lc_pin >= 23 else lc_pin + 1
        m1 = (1 << lc_pin) if lc_pin <= 23 else 0
        m2 = (1 << lc_pin2) if lc_diff else 0
        mask = (m1 | m2) if self.lc_en else 0
        val = (m1 if self.lc.line else 0) | (0 if self.lc.line else m2)
        return ((self.pout & ~mask) | (val & mask)) & M24, (self.poe | mask) & M24

    def step(self, i: EngineInputs):
        c = i.cfg
        cpin, cside, cshift = c["pin"], c["side"], c["shift"]
        out_base, out_count = cpin & 31, (cpin >> 5) & 31
        in_base, set_base, set_count = (cpin >> 10) & 31, (cpin >> 15) & 31, (cpin >> 20) & 7
        jmp_pin = (cpin >> 23) & 31
        side_base = cside & 31
        sbits = min((cside >> 5) & 7, 4)
        edge_pin = (cside >> 8) & 31
        in_right, out_right = bit(cshift, 0), bit(cshift, 1)
        autopush, autopull = bit(cshift, 2), bit(cshift, 3)
        push_th, pull_th = thresh((cshift >> 4) & 63), thresh((cshift >> 10) & 63)
        lc_crctap = bit(c["lc"], 26)

        ins = self.ir
        op, ds, f3, imm16 = ins >> 27, (ins >> 22) & 31, (ins >> 19) & 7, ins & 0xFFFF
        n = 32 if ins & 31 == 0 else ins & 31
        nmask = M32 >> (32 - n)
        dbits = 5 - sbits
        side_val, delay_val = ds >> dbits, ds & ((1 << dbits) - 1)
        side_mask = shl24(mask24(sbits), side_base)
        side_pins = shl24(side_val, side_base)
        exec_ = i.enable and self.ir_v and self.dcnt == 0
        pins_view = shr24(i.pins_in, in_base)
        pull_due = autopull and self.osr_cnt >= pull_th
        crc_busy = self.crc.busy()
        rx = self.rx
        vpins = (i.pins_in & M24) | rx.eof << 24 | rx.err << 25 | rx.active << 26 \
            | int(rx.rcnt != 0) << 27 | self.lc.idle() << 28 | int(crc_busy) << 29 \
            | int(self.txf.empty) << 30
        rx_en_c, rx_clr, rx_take = self.rx_en, 0, 0
        crc_result = self.crc.result(c["ccfg"], c["cxor"])
        amask = (1 << self.aw) - 1

        stall = jump = 0
        target = ins & amask
        x, y, isr, osr, t = self.x, self.y, self.isr, self.osr, self.t
        isrc, osrc, pout, poe = self.isr_cnt, self.osr_cnt, self.pout, self.poe
        evs = evc = 0
        tx_pop = rx_push = rx_drop_c = 0
        rx_din = self.isr
        crc_init = crc_load = lc_push = lc_flush = 0
        lc_en_c = self.lc_en
        ordered = 0
        pw_en = pw_dir = 0
        pw_base, pw_count, pw_data = out_base, out_count, 0

        ssel = f3 if op == OP_IN else (ins >> 14) & 7
        src_v = {0: pins_view, 1: self.x, 2: self.y, 3: self.isr, 4: self.osr, 5: i.now,
                 6: 0 if op == OP_IN else crc_result,
                 7: rx.rbuf if op == OP_IN else self.stamp}[ssel]

        if op == OP_JMP:
            if f3 == 0:
                cond = 1
            elif f3 == 1:
                cond = self.x == 0
            elif f3 == 2:
                cond, x = self.x != 0, (self.x - 1) & M32
            elif f3 == 3:
                cond = self.y == 0
            elif f3 == 4:
                cond, y = self.y != 0, (self.y - 1) & M32
            elif f3 == 5:
                cond = self.x != self.y
            elif f3 == 6:
                cond = bit(vpins, jmp_pin)
            else:
                cond = self.osr_cnt < pull_th
            jump = 1                         # every jmp refetches: 2 cycles, taken or not
            target = (ins & amask) if cond else (self.ir_pc + 1) & amask
        elif op == OP_WAIT:
            src, idx = (ins >> 18) & 7, ins & 31
            wsel = 0 if self.ir_wzero else bit(vpins, self.ir_widx)   # index fixed when IR loaded
            wv = {0: wsel, 1: wsel,
                  2: bit(i.evt_in, idx & 7), 3: self.lc.idle(), 4: int(not crc_busy),
                  5: int(not self.txf.empty)}.get(src, 0)
            stall = int(wv != bit(ins, 21))
        elif op == OP_WAITT:
            if ((i.now - self.t) & M32) >= 0x80000000:
                stall = 1
            else:
                t = (self.t + imm16) & M32
        elif op == OP_IN:
            if f3 == 7:
                if rx.rcnt >= n or (rx.eof and rx.rcnt != 0):
                    rx_take = 1
                else:
                    stall = 1
            idata = src_v & nmask
            if in_right:
                sh = ((self.isr >> n) | (idata << (32 - n))) & M32
            else:
                sh = ((self.isr << n) | idata) & M32
            tmp = min(self.isr_cnt + n, 32)
            if autopush and tmp >= push_th:
                if self.rxf.full:
                    stall = 1
                else:
                    rx_push, rx_din, isr, isrc = 1, sh, 0, 0
            else:
                isr, isrc = sh, tmp
        elif op == OP_OUT:
            osr_eff, osrc_eff = self.osr, self.osr_cnt
            if pull_due:
                if self.txf.empty:
                    stall = 1
                else:
                    tx_pop, osr_eff, osrc_eff = 1, self.txf.dout, 0
            s = osr_eff if out_right else rev32(osr_eff)
            sh = s >> n
            osr = sh if out_right else rev32(sh)
            ordered = s & nmask
            odata = ordered if out_right else rev32(ordered) >> (32 - n)
            osrc = min(osrc_eff + n, 32)
            if f3 == 0:
                pw_en, pw_data = 1, odata & M24
            elif f3 == 1:
                x = odata
            elif f3 == 2:
                y = odata
            elif f3 == 4:
                pw_en, pw_dir, pw_data = 1, 1, odata & M24
            elif f3 == 5:
                jump, target = 1, odata & amask
            elif f3 == 6:
                if crc_busy:
                    stall = 1
                else:
                    crc_load = 1
            elif f3 == 7:
                if not self.lc.can_push(n):
                    stall = 1
                else:
                    lc_push = 1
        elif op == OP_PUSH:
            if not (bit(ins, 21) and self.isr_cnt < push_th):
                if self.rxf.full and bit(ins, 20):
                    stall = 1
                else:
                    rx_push, rx_din, isr, isrc = int(not self.rxf.full), self.isr, 0, 0
                    rx_drop_c = int(self.rxf.full)
        elif op == OP_PULL:
            if not (bit(ins, 21) and self.osr_cnt < pull_th):
                if self.txf.empty:
                    if bit(ins, 20):
                        stall = 1
                    else:
                        osr, osrc = self.x, 0
                else:
                    tx_pop, osr, osrc = 1, self.txf.dout, 0
        elif op == OP_MOV:
            if ssel == 6 and crc_busy:
                stall = 1
            mop = (ins >> 17) & 3
            v = (~src_v & M32) if mop == 1 else rev32(src_v) if mop == 2 else src_v
            if f3 == 0:
                pw_en, pw_data = 1, v & M24
            elif f3 == 1:
                x = v
            elif f3 == 2:
                y = v
            elif f3 == 3:
                isr, isrc = v, 0
            elif f3 == 4:
                osr, osrc = v, 0
            elif f3 == 5:
                t = v
            elif f3 == 6:
                pw_en, pw_dir, pw_data = 1, 1, v & M24
            else:
                jump, target = 1, v & amask
        elif op == OP_SET:
            pw_base, pw_count, pw_data = set_base, set_count, imm16
            if f3 == 0:
                pw_en = 1
            elif f3 == 1:
                x = imm16
            elif f3 == 2:
                y = imm16
            elif f3 == 3:
                pw_en, pw_dir = 1, 1
            elif f3 == 4:
                t = (i.now + imm16) & M32
            elif f3 == 5:
                x = (imm16 << 16) | (self.x & 0xFFFF)
            elif f3 == 6:
                y = (imm16 << 16) | (self.y & 0xFFFF)
            else:
                t = (self.t + imm16) & M32
        elif op == OP_ALU:
            a, other = (self.y, self.x) if bit(ins, 18) else (self.x, self.y)
            b = other if bit(ins, 17) else imm16         # ISA v1: the other scratch register
            r = {0: a + b, 1: a - b, 2: a & b, 3: a | b, 4: a ^ b,
                 5: a << (imm16 & 31), 6: a >> (imm16 & 31)}.get(f3, a) & M32
            if bit(ins, 18):
                y = r
            else:
                x = r
        elif op == OP_STAMP:
            isr, isrc = self.stamp, 32
        elif op == OP_CRC:
            crc_init = 1
        elif op == OP_LC:
            if bit(ins, 4):
                rx_en_c, rx_clr = bit(ins, 0), bit(ins, 1)
            else:
                lc_en_c, lc_flush = bit(ins, 0), bit(ins, 1)
        elif op == OP_EVT:
            if bit(ins, 21):
                evs = 1 << (ins & 7)
            else:
                evc = 1 << (ins & 7)
        elif op in (OP_LD, OP_ST):
            base, m_byte, m_inc = (ins >> 20) & 3, bit(ins, 19), bit(ins, 18)
            reg = {1: self.x, 2: self.y}.get(base, 0)
            baddr = ((reg | ins) & 0x3FF) if m_byte else ((reg | ins) & 0xFF) << 2
            stall = int(bool(i.host_wr) or (op == OP_ST and ssel == 6 and crc_busy))
            jump, target = 1, (baddr >> 2) & amask       # the memory port carries the data address
            if m_inc and base == 1:
                x = (x & ~0x3FF) | ((x + 1) & 0x3FF)
            if m_inc and base == 2:
                y = (y & ~0x3FF) | ((y + 1) & 0x3FF)

        m24 = shl24(mask24(pw_count), pw_base)
        if pw_en:
            val = shl24(pw_data, pw_base) & m24
            if pw_dir:
                poe = (self.poe & ~m24 & M24) | val
            else:
                pout = (self.pout & ~m24 & M24) | val

        commit = bool(exec_) and not stall
        redirect = commit and bool(jump)
        mem_go = commit and op in (OP_LD, OP_ST)
        self.st_cfg = None
        st_mem = None
        if mem_go and op == OP_ST:
            if (ins >> 20) & 3 == 3:
                self.st_cfg = (ins & 15, ((src_v & 0xFF) * 0x01010101) if bit(ins, 19) else src_v)
            elif bit(ins, 19):                           # one byte of the word
                sh = 8 * (baddr & 3)
                st_mem = (target, 0xFF << sh, (src_v & 0xFF) << sh)
            else:
                st_mem = (target, M32, src_v)
        ir_free = (not self.ir_v) or (commit and not jump)
        take = bool(i.enable) and ir_free and bool(self.fv)
        if redirect:
            fetch = target
        elif take:
            fetch = (self.fpc + 1) & amask
        else:
            fetch = self.fpc
        pout_base = pout if commit else self.pout
        pout_next = ((pout_base & ~side_mask & M24) | (side_pins & side_mask)) if sbits else pout_base

        # ---- sub-blocks (their inputs are gated by commit) ----
        if bit(c["lcdiv"], 26):
            tap_valid, tap_bit = rx.tap_valid, rx.tap_bit
        else:
            tap_valid, tap_bit = self.lc.tap_valid, self.lc.tap_bit
        rx_pin = (c["lcdiv"] >> 16) & 31
        rx.clock(self.rx_en, (rx_clr and commit) or i.flush, c["lc"], c["lcdiv"] & 0xFFFF,
                 (c["lcdiv"] >> 16) & 0xFFFF, bit(i.pins_in, rx_pin) if rx_pin <= 23 else 0,
                 rx_take and commit, n)
        self.crc.clock(c["cpoly"], c["cinit"], c["ccfg"], crc_init and commit, lc_crctap,
                       tap_valid, tap_bit, crc_load and commit, ordered, n)
        self.lc.clock(self.lc_en, (lc_flush and commit) or i.flush, c["lc"], c["lcdiv"] & 0xFFFF,
                      lc_push and commit, ordered, n)
        self.txf.clock(i.tx_push, i.tx_wdata, tx_pop and commit, i.flush)
        self.rxf.clock(rx_push and commit, rx_din, i.rx_pop, i.flush)

        # ---- program memory (synchronous read) and IR ----
        dout = self.instr                    # memory output this cycle (before the clock edge)
        if i.imem_wr:
            self.mem[i.imem_waddr & amask] = i.imem_wdata & M32
            self.written.add(i.imem_waddr & amask)
        elif st_mem is not None:
            a_, m_, v_ = st_mem
            self.mem[a_] = (self.mem[a_] & ~m_ & M32) | v_
            self.written.add(a_)
        else:
            self.instr = self.mem[fetch]

        # ---- engine registers ----
        self.evt_set = self.evt_clr = 0
        ev = bit(i.pins_in, edge_pin) if edge_pin <= 23 else 0
        if ev != self.edge_prev:
            self.stamp = i.now
        self.edge_prev = ev
        if i.restart:
            self.fpc = self.fv = self.ir_v = self.dcnt = 0
            self.x = self.y = self.isr = self.osr = self.t = 0
            self.isr_cnt, self.osr_cnt, self.lc_en, self.stalled = 0, 32, 0, 0
            self.rx_en = self.rx_drop = self.ld_b = self.ld_c = 0
            return
        ld_dst0, ld_byte0, ld_sel0 = self.ld_dst, self.ld_byte, self.ld_sel
        ld_c0, held = self.ld_c, self.ir     # clock 3 of an ld: IR holds the loaded word
        ir_v0 = self.ir_v                    # registers update together: use pre-edge values below
        if redirect:
            self.ir_v = 0
        elif self.ld_b:
            self.ir = dout                   # the loaded word, not an instruction
        elif take:
            self.ir, self.ir_pc, self.ir_v = dout, self.fpc, 1
            idx = dout & 31
            if (dout >> 18) & 7 == 1:                 # WAIT pin: IN_BASE-relative
                s_ = in_base + idx
                self.ir_widx, self.ir_wzero = s_ & 31, int(idx > 23 or s_ > 23)
            else:
                self.ir_widx, self.ir_wzero = idx, 0
        elif ir_free:
            self.ir_v = 0
        if not mem_go:                       # an ld or st took the port: fetch the same PC again
            self.fpc = fetch
        self.fv = int(bool(i.enable) and not i.imem_wr and not mem_go)
        self.ld_c, self.ld_b = self.ld_b, int(mem_go and op == OP_LD)
        if mem_go:
            self.ld_dst, self.ld_byte, self.ld_sel = (ins >> 14) & 3, bit(ins, 19), baddr & 3
        self.stalled = int(bool(exec_) and bool(stall))
        if exec_:
            self.pout = pout_next
            if commit:
                self.poe = poe
                self.x, self.y, self.isr, self.osr, self.t = x, y, isr, osr, t
                self.isr_cnt, self.osr_cnt, self.lc_en = isrc, osrc, lc_en_c
                self.rx_en = rx_en_c
                self.rx_drop |= rx_drop_c
                self.dcnt = delay_val
                self.evt_set, self.evt_clr = evs, evc
        elif i.enable and ir_v0 and self.dcnt != 0:
            self.dcnt -= 1
        if ld_c0:                            # never together with exec_ (IR held no instruction)
            v = (held >> (8 * ld_sel0)) & 0xFF if ld_byte0 else held
            if ld_dst0 == 0:
                self.x = v
            elif ld_dst0 == 1:
                self.y = v
            elif ld_dst0 == 2:
                self.isr, self.isr_cnt = v, 0
            else:
                self.osr, self.osr_cnt = v, 0
