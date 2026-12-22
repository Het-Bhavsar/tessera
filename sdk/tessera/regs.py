# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Register map and configuration-word encoders (docs/isa.md, "Host registers").

Shared by the SDK, the chip model and the cocotb tests, so all three agree on every bit.
"""

# ---------------- global registers ----------------
R_ID, R_VERSION, R_TIME, R_SCRATCH = 0x00, 0x01, 0x02, 0x03
R_GPIO_OUT, R_GPIO_OE, R_GPIO_IN, R_CTRL = 0x04, 0x05, 0x06, 0x07
R_IMEM_ADDR, R_IMEM_DATA, R_EVT, R_CAPS = 0x08, 0x09, 0x0A, 0x0B
R_HOSTCFG = 0x0C              # [0] quad host link (VERSION 5)
R_LINK = 0x0D                 # engine links, 2 bits per engine: 0 host, k = engine k-1's TX FIFO (VERSION 6)

ID_VALUE = 0x54455331        # "TES1"
VERSION_VALUE = 0x00000006      # 6: data memory, links (5: quad host link, 4: 16-word RX FIFOs)

# ---------------- per-engine registers (offset within the engine's 16) ----------------
E_TX, E_RX, E_STATUS, E_PIN, E_SIDE, E_SHIFT, E_MASK, E_OD = range(8)
E_LC, E_LCDIV, E_CPOLY, E_CINIT, E_CCFG, E_CXOR, E_CRC, E_X = range(8, 16)

CONFIG_REGS = {"pin": E_PIN, "side": E_SIDE, "shift": E_SHIFT, "mask": E_MASK, "od": E_OD,
               "lc": E_LC, "lcdiv": E_LCDIV, "cpoly": E_CPOLY, "cinit": E_CINIT,
               "ccfg": E_CCFG, "cxor": E_CXOR}


def ereg(eng, off):
    """Address of engine `eng`'s register `off` (engines start at 0x10)."""
    return 0x10 * (eng + 1) + off


# ---------------- pins ----------------
# The 24-bit pin vector: 0-7 ui_in, 8-15 uo_out, 16-23 uio. Host SPI uses ui[0..2] and uo[0].
def ui(n):
    return n


def uo(n):
    return 8 + n


def uio(n):
    return 16 + n


HOST_PINS = {ui(0): "SCK", ui(1): "CS_N", ui(2): "MOSI", uo(0): "MISO"}


# ---------------- configuration words ----------------
def pincfg(out_base=0, out_count=0, in_base=0, set_base=0, set_count=0, jmp_pin=0):
    return (out_base | out_count << 5 | in_base << 10 | set_base << 15
            | set_count << 20 | jmp_pin << 23)


def sidecfg(base=0, bits=0, edge_pin=0):
    return base | bits << 5 | edge_pin << 8


def shiftcfg(in_right=1, out_right=1, autopush=0, autopull=0, push_th=32, pull_th=32):
    return (in_right | out_right << 1 | autopush << 2 | autopull << 3
            | (push_th & 63) << 4 | (pull_th & 63) << 10)


# Line-coder tables: entry {prev bit, bit} -> up to 4 chips (bit i = chip i).
def line_table(entries):
    t = 0
    for (prev, bit), chips in entries.items():
        e = prev << 1 | bit
        for i, c in enumerate(chips):
            t |= c << (4 * e + i)
    return t


# name: (16-bit table, chips per bit K, toggle mode). A new coding is a new entry here,
# not new RTL: the same table drives the transmitter and the receiver.
LINE_CODES = {
    "nrz":        (line_table({(p, b): [b] for p in (0, 1) for b in (0, 1)}),         1, 0),
    "nrzi":       (line_table({(p, b): [1 - b] for p in (0, 1) for b in (0, 1)}),     1, 1),
    "manchester": (line_table({(p, b): ([0, 1] if b else [1, 0]) for p in (0, 1) for b in (0, 1)}), 2, 0),
    "diffman":    (line_table({(p, b): ([0, 1] if b else [1, 1]) for p in (0, 1) for b in (0, 1)}), 2, 1),
    "bmc":        (line_table({(p, b): ([1, 1] if b else [1, 0]) for p in (0, 1) for b in (0, 1)}), 2, 1),
    "miller":     (line_table({(0, 1): [0, 1], (1, 1): [0, 1], (0, 0): [1, 0], (1, 0): [0, 0]}), 2, 1),
    # WS2812 LED data, added 18 Dec 2026 after the RTL was finished: 3 chips per bit,
    # 0 = 100 (short high), 1 = 110 (long high). A table entry, not a hardware block.
    "ws2812":     (line_table({(p, b): ([1, 1, 0] if b else [1, 0, 0]) for p in (0, 1) for b in (0, 1)}), 3, 0),
    # Added 21 Dec 2026 from the Line Code Atlas (docs/line-code-atlas.md), again as table entries:
    # FM0 / biphase-space (a change at every bit start, a 0 adds one in mid bit), Manchester in
    # the G. E. Thomas convention (1 = high then low), and pulse width 1/4 and 3/4.
    "fm0":        (line_table({(p, b): ([1, 0] if b else [1, 1]) for p in (0, 1) for b in (0, 1)}), 2, 1),
    "thomas":     (line_table({(p, b): ([1, 0] if b else [0, 1]) for p in (0, 1) for b in (0, 1)}), 2, 0),
    "pwm4":       (line_table({(p, b): ([1, 1, 1, 0] if b else [1, 0, 0, 0]) for p in (0, 1) for b in (0, 1)}), 4, 0),
}


def lccfg(code, pin, idle=0, diff=0, crc_tap=0, stuff_n=0, stuff_mode=0):
    """LC_CFG: coding table + K + toggle, idle level, differential pair, CRC tap, stuffing
    (stuff_mode 0: a 0 after stuff_n ones, USB/HDLC; 1: complement after stuff_n equal, CAN)."""
    table, k, toggle = LINE_CODES[code] if isinstance(code, str) else code
    return (table | (k - 1) << 16 | toggle << 18 | idle << 19 | diff << 20 | pin << 21
            | crc_tap << 26 | stuff_n << 27 | stuff_mode << 31)


def rxcfg(pin, align=0, eof_n=0, crc=0, inv=0):
    """Receiver configuration, ORed into LC_DIV bits 31:16 (chip clocks stay in 15:0)."""
    return (pin | align << 5 | eof_n << 6 | crc << 10 | inv << 11) << 16


# CRC presets: (width, poly, init, refin, refout, xorout, check value over b"123456789")
CRC_PRESETS = {
    "CRC-32/ISO-HDLC": (32, 0x04C11DB7, 0xFFFFFFFF, 1, 1, 0xFFFFFFFF, 0xCBF43926),
    "CRC-16/IBM-3740": (16, 0x1021, 0xFFFF, 0, 0, 0x0000, 0x29B1),
    "CRC-16/USB":      (16, 0x8005, 0xFFFF, 1, 1, 0xFFFF, 0xB4C8),
    "CRC-15/CAN":      (15, 0x4599, 0x0000, 0, 0, 0x0000, 0x059E),
    "CRC-8/SMBUS":     (8, 0x07, 0x00, 0, 0, 0x00, 0xF4),
    "CRC-5/USB":       (5, 0x05, 0x1F, 1, 1, 0x1F, 0x19),
    "CRC-8/MAXIM-DOW": (8, 0x31, 0x00, 1, 1, 0x00, 0xA1),
    "CRC-16/MODBUS":   (16, 0x8005, 0xFFFF, 1, 1, 0x0000, 0x4B37),
}


def crc_regs(name_or_params):
    """Engine register values (shift, cpoly, cinit, ccfg, cxor) for a CRC preset."""
    p = CRC_PRESETS[name_or_params] if isinstance(name_or_params, str) else name_or_params
    width, poly, init, refin, refout, xorout = p[:6]
    return dict(shift=shiftcfg(out_right=refin), cpoly=poly, cinit=init,
                ccfg=(width - 1) | refout << 5, cxor=xorout)


# ---------------- STATUS fields ----------------
def decode_status(v):
    return dict(pc=v & 0xFF, valid=(v >> 8) & 1, stalled=(v >> 9) & 1, lc_idle=(v >> 10) & 1,
                crc_busy=(v >> 11) & 1, tx_count=(v >> 12) & 7, rx_count=(v >> 15) & 7,
                lc_on=(v >> 18) & 1, rx_active=(v >> 19) & 1, rx_eof=(v >> 20) & 1,
                rx_err=(v >> 21) & 1, rx_bits=(v >> 22) & 63,
                rx_dropped=(v >> 28) & 1)
