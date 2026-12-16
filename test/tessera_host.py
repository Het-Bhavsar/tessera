# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
#
# Host-side driver used by the cocotb tests. It speaks the same SPI protocol
# the Pico 2 firmware will use, so every test exercises the real host path.

import os
import sys

from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "model"))
from tas import assemble  # noqa: E402

CLK_NS = 16          # ~60 MHz (integer period for the simulator)
SCK_HALF = 8         # system clocks per SCK half period (SCK = clk/16)
SCK, CS_N, MOSI = 0, 1, 2

# global registers
R_ID, R_VERSION, R_TIME, R_SCRATCH = 0x00, 0x01, 0x02, 0x03
R_GPIO_OUT, R_GPIO_OE, R_GPIO_IN, R_CTRL = 0x04, 0x05, 0x06, 0x07
R_IMEM_ADDR, R_IMEM_DATA, R_EVT, R_CAPS = 0x08, 0x09, 0x0A, 0x0B
# per-engine register offsets
E_TX, E_RX, E_STATUS, E_PIN, E_SIDE, E_SHIFT, E_MASK, E_OD = range(8)
E_LC, E_LCDIV, E_CPOLY, E_CINIT, E_CCFG, E_CXOR, E_CRC, E_X = range(8, 16)


def ereg(eng, off):
    return 0x10 * (eng + 1) + off


def pincfg(out_base=0, out_count=0, in_base=0, set_base=0, set_count=0, jmp_pin=0):
    return (out_base | out_count << 5 | in_base << 10 | set_base << 15
            | set_count << 20 | jmp_pin << 23)


def sidecfg(base=0, bits=0, edge_pin=0):
    return base | bits << 5 | edge_pin << 8


def shiftcfg(in_right=1, out_right=1, autopush=0, autopull=0, push_th=32, pull_th=32):
    return (in_right | out_right << 1 | autopush << 2 | autopull << 3
            | (push_th & 63) << 4 | (pull_th & 63) << 10)


# Line-coder tables: entry {prev, bit} -> 4 chip bits (bit i = chip i).
def _table(entries):
    t = 0
    for (prev, bit), chips in entries.items():
        e = prev << 1 | bit
        for i, c in enumerate(chips):
            t |= c << (4 * e + i)
    return t


LINE_CODES = {
    #               table                                                        K  toggle
    "nrz":        (_table({(p, b): [b] for p in (0, 1) for b in (0, 1)}),         1, 0),
    "nrzi":       (_table({(p, b): [1 - b] for p in (0, 1) for b in (0, 1)}),     1, 1),
    "manchester": (_table({(p, b): ([0, 1] if b else [1, 0]) for p in (0, 1) for b in (0, 1)}), 2, 0),
    "diffman":    (_table({(p, b): ([0, 1] if b else [1, 1]) for p in (0, 1) for b in (0, 1)}), 2, 1),
    "bmc":        (_table({(p, b): ([1, 1] if b else [1, 0]) for p in (0, 1) for b in (0, 1)}), 2, 1),
    "miller":     (_table({(0, 1): [0, 1], (1, 1): [0, 1], (0, 0): [1, 0], (1, 0): [0, 0]}), 2, 1),
}


def lccfg(code, pin, idle=0, diff=0, crc_tap=0, stuff_n=0, stuff_mode=0):
    table, k, toggle = LINE_CODES[code]
    return (table | (k - 1) << 16 | toggle << 18 | idle << 19 | diff << 20 | pin << 21
            | crc_tap << 26 | stuff_n << 27 | stuff_mode << 31)


class Host:
    """Bit-banged SPI mode 0 host on ui_in[2:0] / uo_out[0], plus helpers."""

    def __init__(self, dut):
        self.dut = dut
        self.ui = 0
        self.set_ui(CS_N, 1)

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
        self.set_ui(CS_N, 0)
        await ClockCycles(self.dut.clk, SCK_HALF)
        for i in range(7, -1, -1):
            await self._xfer_bit((cmd >> i) & 1)
        value = 0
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

    async def push(self, eng, value):
        """Push to an engine's TX FIFO, waiting for space (the FIFOs are 2 deep)."""
        for _ in range(500):
            if (await self.status(eng) >> 12) & 7 < 2:
                break
        else:
            raise AssertionError(f"engine {eng} TX FIFO stayed full")
        await self.write(ereg(eng, E_TX), value)

    async def pop(self, eng):
        return await self.read(ereg(eng, E_RX))

    async def status(self, eng):
        return await self.read(ereg(eng, E_STATUS))

    async def rx_count(self, eng):
        return (await self.status(eng) >> 15) & 7

    async def drain(self, eng, n):
        """Read n words from an engine's RX FIFO, polling as data arrives."""
        got = []
        for _ in range(50 * n + 50):
            if len(got) == n:
                break
            if await self.rx_count(eng):
                got.append(await self.pop(eng))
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
    await ClockCycles(dut.clk, 4)
    return Host(dut)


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


# ---------------- independent reference decoders / encoders ----------------

def uart_decode(samples, bit, nbits=8):
    """Decode 8N1 UART from per-clock samples. Returns (bytes, falling-edge indices)."""
    out, starts, i, n = [], [], 1, len(samples)
    while i < n:
        if samples[i - 1] == 1 and samples[i] == 0:
            mid = i + bit // 2
            if mid + bit * (nbits + 1) >= n:
                break
            if samples[mid] != 0:
                i += 1
                continue
            v = 0
            for k in range(nbits):
                v |= samples[mid + bit * (k + 1)] << k
            assert samples[mid + bit * (nbits + 1)] == 1, "missing stop bit"
            out.append(v)
            starts.append(i)
            i = mid + bit * (nbits + 1)
        else:
            i += 1
    return out, starts


def edge_times(samples):
    return [i for i in range(1, len(samples)) if samples[i] != samples[i - 1]]


def ref_line(bits, code, start_level=0):
    """Reference line coder written from the protocol definitions (not from the tables)."""
    lvl, prev, chips = start_level, 0, []
    for b in bits:
        if code == "nrz":
            chips.append(b)
        elif code == "nrzi":            # USB: 0 = transition, 1 = no transition
            if b == 0:
                lvl ^= 1
            chips.append(lvl)
        elif code == "manchester":      # IEEE 802.3: 1 = low-to-high, 0 = high-to-low
            chips += [0, 1] if b else [1, 0]
        elif code == "diffman":         # always mid transition, 0 adds a start transition
            if b == 0:
                lvl ^= 1
            chips.append(lvl)
            lvl ^= 1
            chips.append(lvl)
        elif code == "bmc":             # biphase mark: start transition, 1 adds mid transition
            lvl ^= 1
            chips.append(lvl)
            if b:
                lvl ^= 1
            chips.append(lvl)
        elif code == "miller":          # 1 = mid transition; 0 after 0 = start transition
            if b == 0 and prev == 0:
                lvl ^= 1
            chips.append(lvl)
            if b:
                lvl ^= 1
            chips.append(lvl)
        prev = b
    return chips


def stuff(bits, n, mode):
    """mode 0: insert 0 after n ones (USB/HDLC). mode 1: insert complement after n equal bits (CAN)."""
    out, run, last = [], 0, None
    for b in bits:
        out.append(b)
        if mode == 0:
            run = run + 1 if b else 0
            if run == n:
                out.append(0)
                run = 0
        else:
            run = run + 1 if b == last else 1
            last = b
            if run == n:
                s = 1 - b
                out.append(s)
                run, last = 1, s
    return out


def crc_bits(bits, width, poly, init, refout=False, xorout=0):
    """Bit-serial CRC over bits in wire order (MSB-first LFSR)."""
    mask = (1 << width) - 1
    crc = init & mask
    for b in bits:
        fb = ((crc >> (width - 1)) & 1) ^ b
        crc = (crc << 1) & mask
        if fb:
            crc ^= poly & mask
    if refout:
        crc = int(f"{crc:0{width}b}"[::-1], 2)
    return (crc ^ xorout) & mask


def contains(haystack, needle):
    h = "".join(map(str, haystack))
    nd = "".join(map(str, needle))
    return nd in h
