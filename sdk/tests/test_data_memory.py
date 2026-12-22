# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""ISA v1 (22 Dec 2026) on the whole-chip model: data memory (ld/st), self-configuration
(st cfg.NAME), register arithmetic and engine links, and the programs that need them. After the
set-up these programs run with no host access: the tests only let clocks pass."""

import random

import pytest

from tessera import Tessera
from tessera.asm import AsmError, assemble, disassemble
from tessera.bench import Bench, attach_model
from tessera.decode import ref_line, uart_decode
from tessera.devices import Bounce, I2cDevice, I2cHostDevice, Script, SpiHostDevice
from tessera.protocols import AutoRateRx, I2cEeprom, SpiFlash, StandaloneLogger, UartRx, UartTx
from tessera.regs import ui, uio, uo


def board():
    dev = Tessera()
    return dev, attach_model(Bench(), dev.model)


def idle(dev, clocks):
    """Let time pass without a single host access."""
    dev.model.tick(clocks)


def test_load_store_and_self_configuration():
    dev = Tessera()
    dev.load(0, """
        set y, T
        ld x, [y]
        mov isr, x
        push
        ldb x, [T*4 + 5]
        mov isr, x
        push
        st [100], x
        add x, y                ; 0xCC + 40
        stb [100*4 + 2], y
        ld isr, [100]
        push
        ld osr, [y++]
        mov isr, y
        push
        mov isr, x
        push
        st cfg.mask, y
done:   jmp done
.org 40
T:      .word 0x12345678, 0xAABBCCDD
""")
    dev.start(1)
    assert dev.drain(0, 5) == [0x12345678, 0xCC, 0x002800CC, 41, 0xCC + 40]
    assert dev.model.cfg[0]["mask"] == 41


@pytest.mark.parametrize("text", ["ld x, [y++ + 12]", "ldb osr, [x + 1023]", "ld isr, [7]", "st [x], now",
                                  "stb [y++], isr", "st [255], crc", "st cfg.lcdiv, x", "add x, y", "xor y, x",
                                  "ldb y, [x] [3]"])
def test_new_instructions_round_trip(text):
    w = assemble(text)
    assert assemble(disassemble(w[0])) == w


@pytest.mark.parametrize("text", ["ld x, [256]", "ldb x, [1024]", "ld t, [0]", "st 5, x", "stb cfg.lc, x", "add x, x",
                                  "shl x, y", "st cfg.nope, x", ".org", ".bytes 256", "x: .word 1\n.org 0"])
def test_bad_lines_are_refused(text):
    with pytest.raises(AsmError):
        assemble(text)


@pytest.mark.parametrize("bounce", [0, 1, 2, 3, 5])
def test_i2c_eeprom_answers_without_a_host(bounce):
    dev, b = board()
    b.net("sda", uio(0))
    b.net("scl", uio(1))
    rng = random.Random(1)
    mem = bytearray(rng.randrange(256) for _ in range(256))
    I2cEeprom(dev, 0, uio(0), addr=0x50, contents=mem)
    host = b.add(I2cHostDevice("sda", "scl", half=75))            # 400 kHz
    if bounce:
        b.add(Bounce("scl", bounce))
    W, R = ("w", 0xA0), ("w", 0xA1)
    s, p = ("start",), ("stop",)
    host.run([s, W, ("w", 0x10), s, R, ("r", 0), ("r", 0), ("r", 1), p])          # random read, 3 bytes
    host.run([s, W, ("w", 0xFE), ("w", 1), ("w", 2), ("w", 3), p])                # write, wraps at 256
    host.run([s, W, ("w", 0xFE), s, R, ("r", 0), ("r", 0), ("r", 0), ("r", 1), p])
    host.run([s, ("w", 0xA2), p])                                                 # somebody else's address
    host.run([s, R, ("r", 1), p])                                                 # current address
    while host.busy():
        idle(dev, 1000)
    mem[0xFE], mem[0xFF], mem[0x00] = 1, 2, 3
    assert host.results[0] == [True, True, True] + list(mem[0x10:0x13])
    assert host.results[1] == [True] * 5
    assert host.results[2] == [True, True, True, 1, 2, 3, mem[1]]
    assert host.results[3] == [False]
    assert host.results[4] == [True, mem[2]]


def test_spi_flash_id_and_read():
    dev, b = board()
    for n, pin in (("mosi", ui(3)), ("sck", ui(4)), ("cs", ui(5)), ("miso", uo(1))):
        b.net(n, pin, push_pull=True)
    data = bytes((i * 37 + 5) & 0xFF for i in range(768))
    SpiFlash(dev, 1, ui(3), uo(1), ui(5), contents=data)
    host = b.add(SpiHostDevice("sck", "cs", "mosi", "miso", half=24, gap=60))
    for frame in (b"\x9f\0\0\0", b"\x05\0",                      # 0x05 is not supported: ignored
                  b"\x03\x00\x01\x40" + b"\0" * 6):                # read from address 0x140
        host.transfer(frame)
        while host.busy():
            idle(dev, 200)
        idle(dev, 60)
    assert host.frames[0][1][1:] == b"\xef\x40\x10"
    assert host.frames[2][1][4:] == data[0x40:0x46]


@pytest.mark.parametrize("chip", [10, 23, 77])
def test_receiver_finds_the_bit_rate_itself(chip):
    dev, b = board()
    b.net("line", ui(3), pull=0)
    rx = AutoRateRx(dev, 0, ui(3), code="manchester", per=2)
    dev.model.tick(50)
    payload = [0xD5AA1234, 0x600DF00D]
    bits = [0] * 24 + [(w >> k) & 1 for w in payload for k in range(32)]
    levels = ref_line(bits, "manchester")
    t0 = b.now + 100
    b.add(Script([(t0 + i * chip, "line", v) for i, v in enumerate(levels)]
                 + [(t0 + len(levels) * chip, "line", 0)]))
    rate, words = rx.receive(3)
    got = [(w >> k) & 1 for w in words for k in range(32)]
    want = bits[24:]
    assert rate == chip
    at = next(i for i in range(33) if got[i:i + 60] == want[:60])  # after what is left of the preamble
    assert got[:at] == [0] * at


def test_engine_link_bridges_two_uarts():
    """UART at 115,200 baud in, 1 Mbaud out: two unchanged programs and one register."""
    dev, b = board()
    b.net("out", uo(1), push_pull=True)
    b.net("in", ui(3))
    from tessera.devices import SerialDevice
    pc = b.add(SerialDevice(tx="in", bit=521))
    peer = b.add(SerialDevice(rx="out", bit=60))
    UartRx(dev, 0, ui(3), baud=115200)
    UartTx(dev, 1, uo(1), baud=1_000_000)
    dev.link({0: 1})
    msg = b"no host in between"
    end = pc.send(msg, at=b.now + 200)
    idle(dev, end - b.now + 2000)
    assert peer.data() == msg and peer.errors == []


def test_standalone_i2c_to_uart_logger():
    dev, b = board()
    b.net("sda", uio(0))
    b.net("scl", uio(1))
    b.net("tx", uo(1), push_pull=True)
    mem = bytearray(256)
    mem[0x05:0x07] = b"\xc1\x9e"
    sensor = b.add(I2cDevice("sda", "scl", 0x18, mem=mem))
    StandaloneLogger(dev, uio(0), uio(1), uo(1), 0x18, 0x05, 2, period_ms=1.0)
    idle(dev, 50_000)
    sensor.mem[0x05:0x07] = b"\x0a\xf0"                            # the reading changes
    idle(dev, 90_000)
    text = bytes(uart_decode(b.trace["tx"], 521)[0])
    lines = text.split(b"\r\n")
    assert lines[0] == b"C19E" and b"0AF0" in lines, text
