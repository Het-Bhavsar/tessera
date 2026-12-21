# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Full-chip golden model: host registers, event lines, pin ownership and I/O registers
around three cycle-exact engine models (tessera.engine_model, checked against the RTL in
lockstep every clock by test/test_lockstep.py).

It mirrors src/tt_um_tessera_het.v at the register interface: one host register access
happens in one clock. Real hosts talk SPI, which takes ~700 clocks per access at SCK =
clk/16; ModelTransport adds that time (tessera.transport) so polling loops behave the same.

    m = ChipModel()
    m.write(R_GPIO_OE, 1 << 9); m.write(R_GPIO_OUT, 1 << 9); m.tick()
    m.uo_out        # bit 1 now high (outputs are registered: one clock of latency)
"""

from .engine_model import M24, M32, RX_FIFO_DEPTH, RX_FIFO_DEPTH_OTHERS, EngineInputs, EngineModel
from .regs import (CONFIG_REGS, E_RX, E_STATUS, E_TX, ID_VALUE, R_CAPS, R_CTRL, R_EVT,
                   R_GPIO_IN, R_GPIO_OE, R_GPIO_OUT, R_ID, R_IMEM_ADDR, R_IMEM_DATA, R_SCRATCH,
                   R_TIME, R_VERSION, VERSION_VALUE, R_HOSTCFG)

NENG = 3
IMEM_AW = 8
CFG_KEYS = ("pin", "side", "shift", "mask", "od", "lc", "lcdiv", "cpoly", "cinit", "ccfg", "cxor")
# EngineInputs.cfg key for each top-level configuration register
_ENG_CFG = {"pin": "pin", "side": "side", "shift": "shift", "lc": "lc", "lcdiv": "lcdiv",
            "cpoly": "cpoly", "cinit": "cinit", "ccfg": "ccfg", "cxor": "cxor"}
_OFF_TO_CFG = {v: k for k, v in CONFIG_REGS.items()}


class ChipModel:
    def __init__(self, neng=NENG, aw=IMEM_AW):
        self.neng, self.aw = neng, aw
        self.reset()

    # ---------------- state ----------------
    def reset(self):
        self.engines = [EngineModel(self.aw, RX_FIFO_DEPTH if e == 0 else RX_FIFO_DEPTH_OTHERS)
                        for e in range(self.neng)]
        self.cfg = [{k: 0 for k in CFG_KEYS} for _ in range(self.neng)]
        self.now = 0
        self.scratch = self.gpio_out = self.gpio_oe = self.eng_en = 0
        self.imem_addr = self.imem_sel = self.evt = 0
        self.quad_en = 0
        self.ui_s1 = self.ui_s2 = self.uio_s1 = self.uio_s2 = 0
        self.uo_q = self.uio_out_q = self.uio_oe_q = 0
        self.ui_in = 0b010            # host SPI idle: CS_N high
        self.uio_in = 0
        self.cycles = 0
        self._watchers = []

    @property
    def pins_in(self):
        """The synchronized 24-bit pin vector the engines see."""
        return (self.uio_s2 << 16 | self.uo_q << 9 | self.ui_s2) & M24

    @property
    def uo_out(self):
        # uo[0] is the host's MISO; with the quad link on, uo[7:5] are MISO lanes 1-3 (0 when idle)
        return (self.uo_q << 1) & (0x1E if self.quad_en else 0xFE)

    @property
    def uio_out(self):
        return self.uio_out_q

    @property
    def uio_oe(self):
        return self.uio_oe_q

    def watch(self, fn):
        """Call fn(model) after every clock (pin recorders, bus models, wires)."""
        self._watchers.append(fn)
        return fn

    # ---------------- engine read-back (src/engine.v, rd_data / status) ----------------
    def _status(self, e):
        m = self.engines[e]
        rx = m.rx
        return ((m.ir_pc & 0xFF) | m.ir_v << 8 | m.stalled << 9 | m.lc.idle() << 10
                | int(m.crc.busy()) << 11 | m.txf.count << 12 | min(m.rxf.count, 7) << 15
                | m.lc_en << 18 | rx.active << 19 | rx.eof << 20 | rx.err << 21
                | (rx.rcnt & 63) << 22 | m.rx_drop << 28)

    def _engine_read(self, e, off):
        m, c = self.engines[e], self.cfg[e]
        if off == E_RX:
            return m.rxf.dout
        if off == E_STATUS:
            return self._status(e)
        if off == 0xE:
            return m.crc.result(c["ccfg"], c["cxor"])
        if off == 0xF:
            return m.x & M32
        return 0

    # ---------------- one clock ----------------
    def tick(self, n=1, write=None, read=None):
        """Advance n clocks. `write=(addr, value)` or `read=addr` happens on the first clock
        (as the SPI block's one-clock register strobe does); a read returns its value."""
        result = None
        for k in range(n):
            w = write if k == 0 else None
            r = read if k == 0 else None
            v = self._clock(w, r)
            if r is not None:
                result = v
        return result

    def _clock(self, write, read):
        addr = (write[0] if write else read if read is not None else 0) & 0x7F
        wdata = (write[1] & M32) if write else 0
        we, re = write is not None, read is not None
        is_eng = 0 < (addr >> 4) <= self.neng
        eidx, ereg = (addr >> 4) - 1, addr & 0xF
        g_we = we and not is_eng
        pins_in = self.pins_in

        # combinational outputs of the current state
        pouts = [m.pins(self._ecfg(e)) for e, m in enumerate(self.engines)]
        rdata = None
        if re:
            if is_eng:
                rdata = self._engine_read(eidx, ereg) if ereg in (1, 2, 0xE, 0xF) else 0
            else:
                rdata = {R_ID: ID_VALUE, R_VERSION: VERSION_VALUE, R_TIME: self.now,
                         R_SCRATCH: self.scratch, R_GPIO_OUT: self.gpio_out,
                         R_GPIO_OE: self.gpio_oe, R_GPIO_IN: pins_in, R_CTRL: self.eng_en,
                         R_IMEM_ADDR: self.imem_sel << 8 | self.imem_addr, R_EVT: self.evt,
                         R_CAPS: 2 << 20 | 1 << 17 | 1 << 16 | (4 << 12) | (self.aw << 8) | self.neng,
                         R_HOSTCFG: self.quad_en}.get(addr, 0)

        out = oe = own = 0
        for e, (pout, poe) in enumerate(pouts):
            mask, od = self.cfg[e]["mask"] & M24, self.cfg[e]["od"] & M24
            out |= mask & ~od & pout
            oe |= mask & ((~od & poe) | (od & poe & ~pout))
            own |= mask
        fin_out = (out | (~own & self.gpio_out)) & M24
        fin_oe = (oe | (~own & self.gpio_oe)) & M24
        evs = evc = 0
        for m in self.engines:
            evs |= m.evt_set
            evc |= m.evt_clr

        # engines
        for e, m in enumerate(self.engines):
            m.step(EngineInputs(
                enable=(self.eng_en >> e) & 1,
                restart=int(g_we and addr == R_CTRL and (wdata >> (8 + e)) & 1),
                flush=int(g_we and addr == R_CTRL and (wdata >> (16 + e)) & 1),
                imem_wr=int(g_we and addr == R_IMEM_DATA and self.imem_sel == e),
                imem_waddr=self.imem_addr, imem_wdata=wdata, now=self.now, pins_in=pins_in,
                evt_in=self.evt, cfg=self._ecfg(e),
                tx_push=int(we and is_eng and eidx == e and ereg == E_TX), tx_wdata=wdata,
                rx_pop=int(re and is_eng and eidx == e and ereg == E_RX)))

        # top-level registers
        if g_we and addr == R_EVT:
            self.evt = wdata & 0xFF
        else:
            self.evt = (self.evt | evs) & ~evc & 0xFF
        if we:
            if not is_eng:
                if addr == R_SCRATCH:
                    self.scratch = wdata
                elif addr == R_GPIO_OUT:
                    self.gpio_out = wdata & M24
                elif addr == R_GPIO_OE:
                    self.gpio_oe = wdata & M24
                elif addr == R_CTRL:
                    self.eng_en = wdata & ((1 << self.neng) - 1)
                elif addr == R_IMEM_ADDR:
                    self.imem_addr, self.imem_sel = wdata & 0xFF, (wdata >> 8) & 3
                elif addr == R_IMEM_DATA:
                    self.imem_addr = (self.imem_addr + 1) & 0xFF
                elif addr == R_HOSTCFG:
                    self.quad_en = wdata & 1
            elif ereg in _OFF_TO_CFG:
                key = _OFF_TO_CFG[ereg]
                self.cfg[eidx][key] = wdata & (M24 if key in ("mask", "od") else M32)
        self.uo_q = (fin_out >> 9) & 0x7F
        self.uio_out_q = (fin_out >> 16) & 0xFF
        self.uio_oe_q = (fin_oe >> 16) & 0xFF
        self.ui_s2, self.ui_s1 = self.ui_s1, self.ui_in & 0xFF
        self.uio_s2, self.uio_s1 = self.uio_s1, self.uio_in & 0xFF
        self.now = (self.now + 1) & M32
        self.cycles += 1
        for fn in self._watchers:
            fn(self)
        return rdata

    def _ecfg(self, e):
        c = self.cfg[e]
        return {_ENG_CFG[k]: c[k] for k in _ENG_CFG}

    # ---------------- register access (one clock each) ----------------
    def write(self, addr, value):
        self.tick(write=(addr, value))

    def read(self, addr):
        return self.tick(read=addr)

    def status_byte(self):
        """The byte host SPI v2 returns during every frame's command byte (sampled when CS_N
        falls): per engine 0-2 {TX FIFO has space, RX FIFO has data}, then 0b01."""
        st = 0
        for m in self.engines[:3]:
            st = st << 2 | int(not m.txf.full) << 1 | int(not m.rxf.empty)
        return (st << (2 * (3 - min(3, self.neng)))) << 2 | 1

    # ---------------- pins ----------------
    def set_ui(self, bit, val):
        self.ui_in = (self.ui_in | 1 << bit) if val else (self.ui_in & ~(1 << bit))

    def pin(self, n):
        """Level of pin n (0-23) as seen outside the chip (driven output, else input)."""
        if n < 8:
            return (self.ui_in >> n) & 1
        if n < 16:
            return (self.uo_out >> (n - 8)) & 1
        b = n - 16
        if (self.uio_oe >> b) & 1:
            return (self.uio_out >> b) & 1
        return (self.uio_in >> b) & 1
