# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
#
# ISA v1 (22 Dec 2026) on the Verilog: data memory (ld/st), self-configuration (st cfg.NAME),
# register arithmetic and engine links, through programs that need them. Where a test says
# "no host", the host port is silent after the set-up (CS_N high, no clock): whatever happens
# on the pins is the chip's own doing. The same programs and device models run beside the
# Python chip model in sdk/tests/test_data_memory.py. The every-clock comparison with the
# golden model covers ld, st and the register ALU too (test_lockstep.py).

import os
import random

import cocotb
from cocotb.triggers import ClockCycles

from tessera_host import pincfg, prog, ref_line, reset, shiftcfg, start_bench, uart_decode

from tessera.bench import Bench
from tessera.devices import (Bounce, I2cDevice, I2cHostDevice, Script, SerialDevice, SpiHostDevice)
from tessera.protocols import AutoRateRx, DmxTx, I2cBus, I2cEeprom, SpiFlash
from tessera.regs import R_CAPS, R_IMEM_ADDR, R_IMEM_DATA, R_LINK

SRAM_ONLY = os.environ.get("FLOP") == "yes"
CLK = 60_000_000
UI3, UI4, UI5, UO1, UIO0, UIO1 = 3, 4, 5, 9, 16, 17


async def load_data(host, eng, word, data):
    data = bytes(data) + b"\0" * (-len(data) % 4)
    await host.write(R_IMEM_ADDR, eng << 8 | word)
    for k in range(0, len(data), 4):
        await host.write(R_IMEM_DATA, int.from_bytes(data[k:k + 4], "little"))


@cocotb.test(skip=SRAM_ONLY)
async def test_ld_st_bytes_words_and_variables(dut):
    """Word and byte loads and stores with every address form, results against plain Python."""
    host = await reset(dut)
    assert (await host.read(R_CAPS) >> 18) & 3 == 3          # data memory and links present
    await host.load(0, """
        set y, 128
        set x, 0
fill:   mov isr, x              ; words 128-131 = 0x01010101 * n, one byte at a time
        stb [x + 512], isr
        add x, 1
        mov osr, x
        out null, 4
        out y, 1                ; bit 4 of x: 16 bytes written
        jmp !y, fill
        set y, 0
next:   ld isr, [y++ + 128]
        push
        mov x, y
        xor x, 4
        jmp !x, more
        jmp next
more:   set x, 0xBEEF
        set xhi, 0xDEAD
        st [200], x
        ldb y, [200*4 + 3]
        add y, x                ; 0xDE + 0xDEADBEEF
        mov isr, y
        push
        stb [200*4 + 1], y
        ld isr, [200]
        push
done:   jmp done
""")
    await host.config(0, shift=shiftcfg(in_right=0, out_right=1))
    await host.start(1)
    got = await host.drain(0, 6)
    words = [int.from_bytes(bytes(range(k, k + 4)), "little") for k in range(0, 16, 4)]
    s = (0xDE + 0xDEADBEEF) & 0xFFFFFFFF
    assert got == words + [s, 0xDEAD00EF | (s & 0xFF) << 8], [hex(w) for w in got]


@cocotb.test(skip=SRAM_ONLY)
async def test_i2c_eeprom_no_host(dut):
    """The chip as a 24C02-style EEPROM at 400 kHz, no host: an outside I2C host does a random
    read, a page write that wraps, reads it back, calls another address (not acknowledged) and
    does a current-address read."""
    host = await reset(dut)
    rng = random.Random(1)
    mem = bytearray(rng.randrange(256) for _ in range(256))
    await host.load(0, prog(I2cEeprom.program, ADDR=0x50))
    await load_data(host, 0, I2cEeprom.DATA_WORD, mem)
    await host.config(0, **I2cEeprom.regs(UIO0))
    bench = Bench()
    bench.net("sda", UIO0)
    bench.net("scl", UIO1)
    far = bench.add(I2cHostDevice("sda", "scl", half=75))
    task = start_bench(dut, host, bench)
    await host.start(1)
    await ClockCycles(dut.clk, 100)
    W, R, s, p = ("w", 0xA0), ("w", 0xA1), ("start",), ("stop",)
    for bounce in (0, 3):                       # clean edges, then an SCL that bounces as on the FPGA
        if bounce:
            bench.add(Bounce("scl", bounce))
        far.results.clear()
        far.run([s, W, ("w", 0x10), s, R, ("r", 0), ("r", 0), ("r", 1), p])
        far.run([s, W, ("w", 0xFE), ("w", 1), ("w", 2), ("w", 3), p])
        far.run([s, W, ("w", 0xFE), s, R, ("r", 0), ("r", 0), ("r", 0), ("r", 1), p])
        far.run([s, ("w", 0xA2), p])
        far.run([s, R, ("r", 1), p])
        while far.busy():
            await ClockCycles(dut.clk, 500)
        assert far.results == [[True, True, True] + list(mem[0x10:0x13]), [True] * 5,
                               [True, True, True, 1, 2, 3, mem[1]], [False], [True, mem[2]]], bounce
    task.kill()


@cocotb.test(skip=SRAM_ONLY)
async def test_spi_flash_no_host(dut):
    """The chip as a small SPI flash, no host: JEDEC ID, an unknown command (ignored), and a
    read of 6 bytes from address 0x140, SCK 1.25 MHz."""
    host = await reset(dut)
    data = bytes((i * 37 + 5) & 0xFF for i in range(768))
    await host.load(1, prog(SpiFlash.program, CS=UI5))
    await load_data(host, 1, 63, b"\xef\x40\x10\0")
    await load_data(host, 1, 64, data[:128])
    await host.config(1, **SpiFlash.regs(UI3, UO1, UI5))
    bench = Bench()
    for n, pin in (("mosi", UI3), ("sck", UI4), ("cs", UI5), ("miso", UO1)):
        bench.net(n, pin, push_pull=True)
    far = bench.add(SpiHostDevice("sck", "cs", "mosi", "miso", half=24))
    task = start_bench(dut, host, bench)
    await host.start(0b0010)
    for frame in (b"\x9f\0\0\0", b"\x05\0", b"\x03\x00\x01\x40" + b"\0" * 6):
        far.transfer(frame)
        while far.busy():
            await ClockCycles(dut.clk, 50)
        await ClockCycles(dut.clk, 60)
    task.kill()
    assert far.frames[0][1][1:] == b"\xef\x40\x10"
    assert far.frames[2][1][4:] == data[0x40:0x46]


@cocotb.test(skip=SRAM_ONLY)
async def test_receiver_sets_its_own_bit_rate(dut):
    """Manchester frames at three bit rates the chip is not told: the engine times the
    preamble, writes its own LC_DIV and decodes the rest of the frame."""
    for chip in (10, 23, 77):
        host = await reset(dut)
        await host.load(0, prog(AutoRateRx.program, **AutoRateRx.defines(UI3, 2, 1, 3)))
        await host.config(0, **AutoRateRx.regs(UI3, "manchester"))
        payload = [0xD5AA1234, 0x600DF00D]
        bits = [0] * 24 + [(w >> k) & 1 for w in payload for k in range(32)]
        levels = ref_line(bits, "manchester")
        bench = Bench()
        bench.net("line", UI3, pull=0)
        task = start_bench(dut, host, bench)
        await host.start(1)
        t0 = bench.now + 100
        bench.add(Script([(t0 + i * chip, "line", v) for i, v in enumerate(levels)]
                         + [(t0 + len(levels) * chip, "line", 0)]))
        got = await host.drain(0, 4)
        task.kill()
        assert got[0] == chip, f"found {got[0]} clocks per chip, sent {chip}"
        rx = [(w >> k) & 1 for w in got[1:] for k in range(32)]
        assert any(rx[i:i + 60] == bits[24:84] and not any(rx[:i]) for i in range(33))


@cocotb.test()
async def test_link_uart_to_uart_no_host(dut):
    """Engine link: UART in at 115,200 baud on engine 0, out at 1 Mbaud on engine 1. Two
    unchanged programs and the LINK register; the host is silent while 18 bytes cross."""
    host = await reset(dut)
    await host.load(0, prog("uart/rx.tas", BIT=521))
    await host.config(0, pin=pincfg(in_base=UI3), shift=shiftcfg(in_right=1))
    await host.load(1, prog("uart/tx.tas", BIT=60))
    await host.config(1, **DmxTx.regs(UO1))
    await host.write(R_LINK, 2 << 0)                          # engine 0 RX -> engine 1 TX
    bench = Bench()
    bench.net("out", UO1, push_pull=True)
    bench.net("in", UI3)
    pc = bench.add(SerialDevice(tx="in", bit=521))
    peer = bench.add(SerialDevice(rx="out", bit=60))
    task = start_bench(dut, host, bench)
    await host.start(0b0011)
    msg = b"no host in between"
    end = pc.send(msg, at=bench.now + 200)
    while bench.now < end + 2000:
        await ClockCycles(dut.clk, 500)
    task.kill()
    assert peer.data() == msg and peer.errors == []


@cocotb.test(skip=SRAM_ONLY)
async def test_link_ring_under_host_traffic(dut):
    """Words go round engine 2 -> 0 -> 1 as fast as the links carry them while the host keeps
    reading and writing other registers: none lost, none doubled, in order. The host sees no
    data and no space on linked FIFO sides, and its reads stay right."""
    host = await reset(dut)
    await host.load(2, """
        set x, 0
loop:   add x, 1
        mov isr, x
        push block
        jmp loop
""")
    relay = """
loop:   pull block
        mov isr, osr
        push block
        jmp loop
"""
    await host.load(0, relay)
    await host.load(1, relay)
    await host.write(R_LINK, 1 << 4 | 2 << 0)                 # 2 -> 0, 0 -> 1
    await host.start(0b0111)
    rng, got = random.Random(5), []
    while len(got) < 300:
        ok, v = await host.try_pop(1)
        if ok:
            got.append(v)
        r = rng.random()
        if r < 0.2:
            k = rng.getrandbits(32)
            await host.write(0x03, k)
            assert await host.read(0x03) == k
            assert (host.last_status >> 6) & 1 == 0 and (host.last_status >> 5) & 1 == 0
        elif r < 0.3:
            await host.write(0x10 + 0xB, rng.getrandbits(32))   # engine 0's CRC_INIT (unused here)
    assert got == list(range(1, len(got) + 1))


@cocotb.test(skip=SRAM_ONLY)
async def test_standalone_i2c_logger_no_host(dut):
    """All three engines with no host: engine 2 plays an I2C register read from its memory,
    engine 0 runs it on the bus, engine 1 prints the two bytes in hex on a UART at 1 Mbaud. The
    sensor's value changes between readings and the text follows."""
    host = await reset(dut)
    cmds = [w for w, _ in I2cBus.commands(0x18, write=b"\x05", read=2)]
    await host.load(0, prog(I2cBus.program, H=75))
    await host.config(0, **I2cBus.regs(UIO0, UIO1))
    await host.load(1, prog("standalone/hexlog.tas", BIT=60, SKIP=3, COUNT=2))
    await host.config(1, **DmxTx.regs(UO1))
    await host.load(2, prog("standalone/player.tas", COUNT=len(cmds), SCRIPT=64, PERIOD=1))
    await load_data(host, 2, 64, b"".join(w.to_bytes(4, "little") for w in cmds))
    await host.write(R_LINK, 1 << 4 | 2 << 0)
    bench = Bench()
    bench.net("sda", UIO0)
    bench.net("scl", UIO1)
    bench.net("tx", UO1, push_pull=True)
    mem = bytearray(256)
    mem[5:7] = b"\xc1\x9e"
    sensor = bench.add(I2cDevice("sda", "scl", 0x18, mem=mem))
    task = start_bench(dut, host, bench)
    await host.start(0b0111)
    await ClockCycles(dut.clk, 40_000)
    sensor.mem[5:7] = b"\x0a\xf0"
    await ClockCycles(dut.clk, 60_000)
    task.kill()
    text = bytes(uart_decode(bench.trace["tx"], 60)[0])
    assert text == b"C19E\r\n0AF0\r\n", text
