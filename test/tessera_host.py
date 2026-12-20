# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
#
# Host-side driver used by the cocotb tests. It speaks the same SPI protocol
# the Pico 2 firmware will use, so every test exercises the real host path.

import os
import sys

from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "sdk"))
from tessera.asm import assemble  # noqa: E402
from tessera.regs import (E_CCFG, E_CINIT, E_CPOLY, E_CRC, E_CXOR, E_LC, E_LCDIV, E_MASK,  # noqa: E402,F401
                          E_OD, E_PIN, E_RX, E_SHIFT, E_SIDE, E_STATUS, E_TX, E_X, LINE_CODES,
                          R_CAPS, R_CTRL, R_EVT, R_GPIO_IN, R_GPIO_OE, R_GPIO_OUT, R_ID,
                          R_IMEM_ADDR, R_IMEM_DATA, R_SCRATCH, R_TIME, R_VERSION, ereg, lccfg,
                          line_table, pincfg, rxcfg, shiftcfg, sidecfg)
# independent reference decoders/encoders, shared with the SDK's own tests
from tessera.decode import (contains, crc_bits, edge_times, i2c_decode, ref_line,  # noqa: E402,F401
                            spi_decode, stuff, to_bits, to_words, uart_decode)

PROGRAMS = os.path.join(os.path.dirname(__file__), "..", "sdk", "tessera", "programs")

CLK_NS = 16          # ~60 MHz (integer period for the simulator)
# System clocks per SCK half period. Host SPI v2 allows SCK up to clk/8 (SCK_HALF = 4, the
# default here, 7.5 MHz at 60 MHz); TESSERA_SCK_HALF=8 runs the old clk/16 rate.
SCK_HALF = int(os.environ.get("TESSERA_SCK_HALF", "4"))
SCK, CS_N, MOSI = 0, 1, 2
QUAD_IN = (2, 5, 6, 7)      # MOSI lanes 0-3 on ui_in (quad host link, VERSION 5)
QUAD_OUT = (0, 5, 6, 7)     # MISO lanes 0-3 on uo_out
R_HOSTCFG = 0x0C


def prog(name, **defines):
    """Source text of a bundled program with constants prepended."""
    with open(os.path.join(PROGRAMS, name)) as f:
        text = f.read()
    return "".join(f".define {k} {v}\n" for k, v in defines.items()) + text


class Host:
    """Bit-banged SPI mode 0 host on ui_in[2:0] / uo_out[0], plus helpers."""

    def __init__(self, dut):
        self.dut = dut
        self.ui = 0
        self.quad = False
        self.set_ui(CS_N, 1)

    async def set_quad(self, on):
        """Switch the host link to 4 lanes (HOSTCFG[0]); takes effect from the next frame."""
        await self.write(R_HOSTCFG, 1 if on else 0)
        self.quad = bool(on)

    async def _xfer_nibble(self, out):
        for lane, b in enumerate(QUAD_IN):
            self.set_ui(b, (out >> lane) & 1)
        await ClockCycles(self.dut.clk, SCK_HALF)
        self.set_ui(SCK, 1)
        uo = int(self.dut.uo_out.value)
        got = sum(((uo >> b) & 1) << lane for lane, b in enumerate(QUAD_OUT))
        await ClockCycles(self.dut.clk, SCK_HALF)
        self.set_ui(SCK, 0)
        return got

    def set_ui(self, bit, val):
        if val:
            self.ui |= 1 << bit
        else:
            self.ui &= ~(1 << bit)
        self.dut.ui_in.value = self.ui

    async def _xfer_bit(self, out_bit):
        self.set_ui(MOSI, out_bit)
        await ClockCycles(self.dut.clk, SCK_HALF)
        self.set_ui(SCK, 1)
        in_bit = int(self.dut.uo_out.value) & 1
        await ClockCycles(self.dut.clk, SCK_HALF)
        self.set_ui(SCK, 0)
        return in_bit

    async def frame(self, cmd, data_out=0):
        """One 40-bit frame. Returns the 32 data bits; the status byte that came back on MISO
        during the command byte is left in self.last_status (host SPI v2)."""
        quad = self.quad
        self.set_ui(CS_N, 0)
        await ClockCycles(self.dut.clk, SCK_HALF)
        st = 0
        value = 0
        if quad:                     # 2 command nibbles, then 8 data nibbles, MSB nibble first
            for i in (4, 0):
                st = (st << 4) | await self._xfer_nibble((cmd >> i) & 0xF)
            self.last_status = st
            for i in range(28, -1, -4):
                value = (value << 4) | await self._xfer_nibble((data_out >> i) & 0xF)
        else:
            for i in range(7, -1, -1):
                st = (st << 1) | await self._xfer_bit((cmd >> i) & 1)
            self.last_status = st
            for i in range(31, -1, -1):
                value = (value << 1) | await self._xfer_bit((data_out >> i) & 1)
        await ClockCycles(self.dut.clk, SCK_HALF)
        self.set_ui(CS_N, 1)
        await ClockCycles(self.dut.clk, 4 * SCK_HALF)
        return value

    async def read(self, addr):
        return await self.frame(addr & 0x7F)

    async def write(self, addr, value):
        await self.frame(0x80 | (addr & 0x7F), value & 0xFFFFFFFF)

    # ---- engine helpers ----
    async def load(self, eng, source):
        words = assemble(source)
        await self.write(R_IMEM_ADDR, eng << 8)
        for w in words:
            await self.write(R_IMEM_DATA, w)
        return words

    async def config(self, eng, **regs):
        names = {"pin": E_PIN, "side": E_SIDE, "shift": E_SHIFT, "mask": E_MASK, "od": E_OD,
                 "lc": E_LC, "lcdiv": E_LCDIV, "cpoly": E_CPOLY, "cinit": E_CINIT,
                 "ccfg": E_CCFG, "cxor": E_CXOR}
        for k, v in regs.items():
            await self.write(ereg(eng, names[k]), v)

    async def start(self, enable_mask, restart_mask=None):
        if restart_mask is None:
            restart_mask = enable_mask
        await self.write(R_CTRL, (restart_mask << 8) | enable_mask)

    # The status byte of every frame (host SPI v2): engine e's {TX space, RX data} flags are
    # bits 7-2e and 6-2e, captured when CS_N fell; bits 1:0 are always 0b01.
    @staticmethod
    def tx_space(st, eng):
        return (st >> (7 - 2 * eng)) & 1

    @staticmethod
    def rx_ready(st, eng):
        return (st >> (6 - 2 * eng)) & 1

    async def push(self, eng, value):
        """Push to an engine's TX FIFO (2 deep) in one frame per try: the status byte of the
        same frame says whether there was room; a push into a full FIFO is dropped, so retry."""
        for _ in range(2000):
            await self.write(ereg(eng, E_TX), value)
            assert self.last_status & 3 == 1, f"status byte marker wrong: {self.last_status:#x}"
            if self.tx_space(self.last_status, eng):
                return
        raise AssertionError(f"engine {eng} TX FIFO stayed full")

    async def try_pop(self, eng):
        """One frame: (True, word) if the RX FIFO had data, else (False, None)."""
        v = await self.read(ereg(eng, E_RX))
        return (True, v) if self.rx_ready(self.last_status, eng) else (False, None)

    async def pop(self, eng):
        return await self.read(ereg(eng, E_RX))

    async def status(self, eng):
        return await self.read(ereg(eng, E_STATUS))

    async def rx_count(self, eng):
        return (await self.status(eng) >> 15) & 7

    async def drain(self, eng, n):
        """Read n words from an engine's RX FIFO: one frame per try, valid when the frame's
        status byte says the FIFO had data (a pop from an empty FIFO changes nothing)."""
        got = []
        # time budget, not a try count: ~(50 n + 50) x 1,400 clocks whatever the SCK rate
        frame_clocks = (26 if self.quad else 86) * SCK_HALF
        for _ in range((50 * n + 50) * 1400 // frame_clocks):
            if len(got) == n:
                break
            ok, v = await self.try_pop(eng)
            if ok:
                got.append(v)
        assert len(got) == n, f"engine {eng}: only {len(got)} of {n} words arrived"
        return got


async def reset(dut):
    cocotb_clock = Clock(dut.clk, CLK_NS, unit="ns")
    import cocotb
    cocotb.start_soon(cocotb_clock.start())
    dut.ena.value = 1
    dut.ui_in.value = 0b010
    dut.uio_in.value = 0
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 10)
    dut.rst_n.value = 1
    # 2 clocks for the registered reset (since 20 Dec), then 2 for the input synchronizers
    # (which read CS_N as 0 during reset) and 2 for the registered MISO pin
    await ClockCycles(dut.clk, 6)
    return Host(dut)


def start_bench(dut, host, bench):
    """Run a tessera.bench.Bench (wires, pull-ups, device models) beside the Verilog, one step
    per clock: the same device models the SDK runs beside the Python chip model."""
    import cocotb
    state = {"uio": 0}

    def set_uio(b, v):
        state["uio"] = (state["uio"] & ~(1 << b)) | (v << b)
        dut.uio_in.value = state["uio"]

    from cocotb.triggers import FallingEdge, ReadOnly

    async def run():
        # Same timing as tessera.bench.attach_model: read the outputs settled after a rising
        # edge, apply the new input levels before the next one.
        while True:
            await RisingEdge(dut.clk)
            await ReadOnly()
            out24 = (int(dut.uo_out.value) << 8) | (int(dut.uio_out.value) << 16)
            oe24 = (0xFE << 8) | (int(dut.uio_oe.value) << 16)
            sets = []
            bench.step(out24, oe24, lambda b, v: sets.append((0, b, v)),
                       lambda b, v: sets.append((1, b, v)))
            await FallingEdge(dut.clk)
            for kind, b, v in sets:
                (set_uio if kind else host.set_ui)(b, v)
    return cocotb.start_soon(run())


class PinRecorder:
    """Records one pin of the 24-bit pin vector every clock."""

    def __init__(self, dut, pin):
        self.dut, self.pin, self.samples, self.running = dut, pin, [], True

    def _read(self):
        if self.pin < 8:
            return (int(self.dut.ui_in.value) >> self.pin) & 1
        if self.pin < 16:
            return (int(self.dut.uo_out.value) >> (self.pin - 8)) & 1
        return (int(self.dut.uio_out.value) >> (self.pin - 16)) & 1

    async def run(self):
        while self.running:
            await RisingEdge(self.dut.clk)
            self.samples.append(self._read())
