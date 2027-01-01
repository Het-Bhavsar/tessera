# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""SDK tests: every protocol driver on the chip model (golden model of the whole chip),
checked with the independent decoders in tessera.decode. Run: cd sdk && python -m pytest"""

import glob
import os
import random

import pytest

from tessera import Tessera, assemble, disassemble
from tessera.decode import (crc_bits, edge_times, i2c_decode, ref_line, spi_decode, stuff,
                            to_bits, to_words, uart_decode, contains)
from tessera.protocols import Crc, I2cHost, LineRx, LineTx, SpiHost, UartRx, UartTx
from tessera.regs import CRC_PRESETS, ui, uio, uo
from tessera.sim import I2cTarget, Recorder, UartSource, wire

PROGRAMS = os.path.join(os.path.dirname(__file__), "..", "tessera", "programs")
DEFINES = dict(BIT=20, TAB=231, DATA=152, BUF=181, MAX=296, ADDR=0x50, PER=2, LOG=4, RXCFG=0, SKIP=3, SCRIPT=64, PERIOD=1, FIRST=1, START=600, TH=30, DEL=20, GAP=700, BITS=26, PULSE=50, HALF=8, CPOL=0, Q=7, H=16, H2=8, COUNT=3, L=9, CS=5, SCK=4, INH=6600,
               TE=1250, TMO=568, BRK=10560, MAB=720, US=60, Q8=3000, Q25=2500, S=2550,
               C=39, NL=346, NB=22, LS1=2704, LSQ=2702, S0=1659, S1A=2517, S1B=2517,
               N=32, DEV=0x50, PAGE=256, POLL=0, MS=60, TICK=3000, SYNC=9, CLK=3, TNE=60000, TR=2400, TS=4200,
               TV=3600, TB=6000, HDR=1, TRIES0=4,
               R=172, RST=0, REC=0, ROLE=0, WAIT=600, SIZE=256, TAIL=20)


def test_info():
    assert Tessera().info() == dict(id="TES1", version=6, engines=3, program_words=256,
                                   rx_fifo_words=16, status_byte=True,
                                   rx_fifo_words_others=4, quad_link=True)


@pytest.mark.parametrize("path", sorted(glob.glob(os.path.join(PROGRAMS, "*", "*.tas"))))
def test_disassembler_round_trip(path):
    src = open(path).read()
    sideset = next((int(l.split()[1]) for l in src.splitlines() if l.strip().startswith(".side_set")), 0)
    words = assemble(src, DEFINES)
    head = f".side_set {sideset}\n" if sideset else ""
    again = assemble(head + "\n".join(disassemble(w, sideset) for w in words))
    assert again == words


@pytest.mark.parametrize("baud", [3_000_000, 1_000_000, 115_200])
def test_uart_tx(baud):
    dev = Tessera()
    rec = Recorder(dev.model, {"tx": uo(1)})
    u = UartTx(dev, 0, uo(1), baud=baud)
    data = b"\x55\xa3\x00\xff" if baud > 200_000 else b"OK"
    u.write(data)
    dev.wait(11 * u.bit * len(data))
    got, starts = uart_decode(rec["tx"], u.bit)
    assert bytes(got) == data
    for s in starts:                                   # every edge on the bit grid
        assert all((e - s) % u.bit == 0 for e in edge_times(rec["tx"]) if s <= e < s + 9 * u.bit)


def test_uart_rx():
    dev = Tessera()
    data = b"\x00\x5a\xff\x81"
    dev.model.set_ui(3, 1)                             # line idles high
    rx = UartRx(dev, 2, ui(3), baud=30_000)            # 2000 clocks per bit
    UartSource(dev.model, ui(3), 2000, data)
    assert rx.read(len(data)) == data


@pytest.mark.parametrize("mode", [0, 1, 2, 3])
def test_spi_modes_loopback(mode):
    dev = Tessera()
    rec = Recorder(dev.model, {"mosi": uo(1), "sck": uo(2)})
    wire(dev.model, uo(1), 4)                          # MOSI -> MISO (ui4)
    spi = SpiHost(dev, 1, mosi=uo(1), sck=uo(2), miso=ui(4), hz=3_750_000, mode=mode)
    data = bytes([0xA5, 0x3C, 0x01, 0xFE])
    assert spi.transfer(data) == data
    cpol = mode >> 1
    assert rec["sck"][-1] == cpol, "SCK must rest at CPOL"
    # SCK is 0 until the program drives its idle level (CPOL=1): the host asserts CS after that
    t0 = rec["sck"].index(cpol) if cpol else 0
    assert bytes(spi_decode(rec["mosi"][t0:], rec["sck"][t0:], cpol=cpol, cpha=mode & 1)) == data


@pytest.mark.parametrize("hz", [100_000, 400_000])
def test_i2c_write_standard_rates(hz):
    dev = Tessera()
    rec = Recorder(dev.model, {"sda": uio(0), "scl": uio(1)})
    target = I2cTarget(dev.model, uio(0), uio(1), 0x50)
    i2c = I2cHost(dev, 0, sda=uio(0), scl=uio(1), hz=hz)
    assert i2c.write(0x50, 0x5C) == (True, True)
    assert target.bytes == [0xA0, 0x5C] and target.starts == 1 and target.stops == 1
    assert i2c_decode(rec["sda"], rec["scl"]) == [[(0xA0, True), (0x5C, True)]]
    rises = [i for i in range(1, len(rec["scl"])) if rec["scl"][i] and not rec["scl"][i - 1]]
    periods = {b - a for a, b in zip(rises[1:], rises[2:9])}
    assert periods == {2 * i2c.half}, f"SCL period {periods}, expected {2 * i2c.half} clocks"


def test_i2c_nack_wrong_address():
    dev = Tessera()
    I2cTarget(dev.model, uio(0), uio(1), 0x50)
    assert I2cHost(dev, 0, sda=uio(0), scl=uio(1), hz=400_000).write(0x51, 0x00) == (False, False)


@pytest.mark.parametrize("name", sorted(CRC_PRESETS))
def test_crc_presets(name):
    dev = Tessera()
    assert Crc(dev, 0, name).compute(b"123456789") == CRC_PRESETS[name][6]


@pytest.mark.parametrize("code", ["nrz", "nrzi", "manchester", "diffman", "bmc", "miller"])
def test_line_codes(code):
    dev = Tessera()
    rng = random.Random(7)
    words = [rng.getrandbits(32) for _ in range(2)]
    rec = Recorder(dev.model, {"line": uo(3)})
    LineTx(dev, 0, uo(3), code=code, chip_clocks=3).send(words)
    dev.wait(64 * 2 * 3 + 200)
    bits = [(w >> k) & 1 for w in words for k in range(32)]
    assert contains(rec["line"], [c for c in ref_line(bits, code) for _ in range(3)])


def test_usb_style_stuffing_nrzi_crc_tap():
    dev = Tessera()
    words = [0xFFFF00FF, 0x7E7EFFFF]
    rec = Recorder(dev.model, {"line": uo(3)})
    LineTx(dev, 0, uo(3), code="nrzi", chip_clocks=5, idle=1, stuff_n=6, stuff_mode=0,
           crc=(16, 0x8005, 0xFFFF, 1, 0, 0)).send(words)
    dev.wait(80 * 5 + 200)
    bits = to_bits(b"".join(w.to_bytes(4, "little") for w in words))
    wire_bits = stuff(bits, 6, 0)
    assert contains(rec["line"], [c for c in ref_line(wire_bits, "nrzi", 1) for _ in range(5)])
    assert dev.crc(0) == crc_bits(bits, 16, 0x8005, 0xFFFF)


def test_manchester_tx_to_rx_same_table():
    dev = Tessera()
    data = [0x55, 0xD5, 0xDE, 0xAD, 0xBE, 0xEF, 0x01, 0x23]
    wire(dev.model, uo(3), 4)
    rx = LineRx(dev, 1, ui(4), code="manchester", chip_clocks=3, align=1)
    LineTx(dev, 0, uo(3), code="manchester", chip_clocks=3).send(to_words(data))
    assert rx.receive(2) == to_words(data)


def test_manchester_rx_with_late_falling_edges():
    """Real pads can fall later than they rise: on the Vaaman every high pulse came back 1 clock
    longer (21 Dec 2026). A 2-chip high then outlasts 2 chip periods and must not end the frame."""
    data = [0x55, 0xD5, 0xDE, 0xAD, 0xBE, 0xEF, 0x01, 0x23]
    for chip in (3, 4, 6, 12):
        dev = Tessera()
        prev = [0]

        def late_fall(m):
            v = m.pin(uo(3))
            m.set_ui(4, v | prev[0])
            prev[0] = v
        dev.model.watch(late_fall)
        rx = LineRx(dev, 1, ui(4), code="manchester", chip_clocks=chip, align=1)
        LineTx(dev, 0, uo(3), code="manchester", chip_clocks=chip).send(to_words(data))
        assert rx.receive(2) == to_words(data), f"chip_clocks={chip}"


def test_three_engines_at_once():
    dev = Tessera()
    rec = Recorder(dev.model, {"tx": uo(1), "mosi": uo(4), "sck": uo(5)})
    dev.model.set_ui(3, 1)
    tx = UartTx(dev, 0, uo(1), baud=2_500_000)
    spi = SpiHost(dev, 1, mosi=uo(4), sck=uo(5), miso=ui(5))
    rx = UartRx(dev, 2, ui(3), baud=30_000)
    UartSource(dev.model, ui(3), 2000, b"\xc3")
    tx.write(b"\x12\xef")
    spi.transfer(b"\x96")
    assert rx.read(1) == b"\xc3"
    assert bytes(uart_decode(rec["tx"], tx.bit)[0]) == b"\x12\xef"
    assert spi_decode(rec["mosi"], rec["sck"]) == [0x96]


def test_reprogram_engine_between_protocols():
    """One engine, three protocols in a row, no chip reset: creating a driver stops the engine,
    flushes what the last program left in its FIFOs and loads the new program. Another engine
    keeps sending UART the whole time."""
    dev = Tessera()
    rec = Recorder(dev.model, {"u0": uo(1), "a": uo(4), "b": uo(5)})
    wire(dev.model, uo(4), 5)                          # engine 1's data pin loops back to ui5
    bg = UartTx(dev, 0, uo(1), baud=2_500_000)
    bg.write(b"\x11")
    spi = SpiHost(dev, 1, mosi=uo(4), sck=uo(5), miso=ui(5))
    dev.push(1, 0x96 << 24)                            # raw push: its echo stays unread in RX
    dev.wait(400)
    assert dev.status(1)["rx_count"] == 1
    cut1 = len(rec["a"])
    bg.write(b"\x22")
    uart = UartTx(dev, 1, uo(4), baud=2_000_000)       # same engine, same pin, new protocol
    assert dev.status(1)["rx_count"] == 0, "the old program's unread word is gone"
    uart.write(b"\x5a\xe1")
    dev.wait(11 * uart.bit * 2)
    cut2 = len(rec["a"])
    bg.write(b"\x33")
    spi = SpiHost(dev, 1, mosi=uo(4), sck=uo(5), miso=ui(5), mode=3)
    assert spi.transfer(b"\xa5\x3c") == b"\xa5\x3c"
    bg.write(b"\x44")
    dev.wait(11 * bg.bit)
    assert spi_decode(rec["a"][:cut1], rec["b"][:cut1]) == [0x96]
    assert bytes(uart_decode(rec["a"][cut1:cut2], uart.bit)[0]) == b"\x5a\xe1"
    assert spi_decode(rec["a"][cut2:], rec["b"][cut2:], cpol=1, cpha=1) == [0xA5, 0x3C]
    assert bytes(uart_decode(rec["u0"], bg.bit)[0]) == b"\x11\x22\x33\x44"
