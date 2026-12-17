# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
#
# Protocols added as firmware only (no RTL change): I2C read with clock stretching, SPI
# target, JTAG, SWD, PS/2, full CAN frames, USB packets, 10BASE-T frames. The far end of each
# wire is a device model from sdk/tessera/devices.py (written from the protocol
# specifications), run on the same Bench the SDK uses beside the Python chip model; recorded
# waveforms are checked again by independent decoders in sdk/tessera/decode.py.

import os

import cocotb
from cocotb.triggers import ClockCycles

from tessera_host import PinRecorder, prog, reset, start_bench

from tessera.bench import Bench
from tessera.decode import can_decode, eth_decode, i2c_decode, ps2_decode, ps2_word, usb_decode
from tessera.devices import (CanNode, I2cDevice, JtagTap, Ps2Keyboard, Script, SpiHostDevice,
                             SwdTarget)
from tessera.protocols import (CanRx, CanTx, I2cBus, JtagHost, Ps2Device, Ps2Host, SpiTarget,
                               SwdHost, UsbTx, EthTx)

SRAM_ONLY = os.environ.get("FLOP") == "yes"          # these programs need more than 16 words
UIO = 16


async def run_cmds(host, eng, cmds):
    """Async twin of tessera.protocols.Commands._run (never deadlocks on the 2-deep FIFOs)."""
    out, pending = [], 0
    for word, res in cmds:
        while (await host.status(eng) >> 12) & 7 >= 2:
            if pending and await host.rx_count(eng):
                out.append(await host.pop(eng))
                pending -= 1
        await host.write(0x10 * (eng + 1), word)
        pending += res
    if pending:
        out += await host.drain(eng, pending)
    return out


async def setup(dut, eng, program, regs, **defines):
    host = await reset(dut)
    await host.load(eng, prog(program, **defines))
    await host.config(eng, **regs)
    return host


@cocotb.test(skip=SRAM_ONLY)
async def test_i2c_read_and_clock_stretching(dut):
    """I2C register write, register read (repeated START, ACK/NACK), a NACKed address and a
    plain read, at 400 kHz with a target that stretches SCL after every byte and at 100 kHz
    without. Checked by the target model and by an independent bus decoder."""
    for hz, stretch in ((400_000, 120), (100_000, 0)):
        sda, scl = UIO + 0, UIO + 1
        host = await setup(dut, 0, I2cBus.program, I2cBus.regs(sda, scl), H=30_000_000 // hz)
        bench = Bench()
        bench.net("sda", sda)
        bench.net("scl", scl)
        mem = bytes((i * 7 + 3) & 0xFF for i in range(256))
        tgt = bench.add(I2cDevice("sda", "scl", 0x50, mem=mem, stretch=stretch))
        task = start_bench(dut, host, bench)
        await host.start(0b0001)

        async def txn(addr, write=b"", read=0):
            cmds = I2cBus.commands(addr, write, read)
            return I2cBus.results(cmds, await run_cmds(host, 0, cmds))

        acks, _ = await txn(0x50, write=bytes([0x10, 0xAA, 0xBB]))
        assert acks == [True] * 4, acks
        acks, data = await txn(0x50, write=bytes([0x10]), read=3)
        assert acks == [True, True, True] and data == bytes([0xAA, 0xBB, mem[0x12]]), (acks, data)
        acks, _ = await txn(0x51, write=b"\x00")
        assert acks == [False, False], "a missing target must NACK"
        acks, data = await txn(0x50, read=2)
        assert data == mem[0x13:0x15], data
        await ClockCycles(dut.clk, 1000)
        assert tgt.mem[0x10:0x12] == b"\xaa\xbb"
        assert (tgt.stretched > 0) == (stretch > 0)
        bus = i2c_decode(bench.trace["sda"], bench.trace["scl"])
        assert bus[1:3] == [[(0xA0, True), (0x10, True)],
                            [(0xA1, True), (0xAA, True), (0xBB, True), (mem[0x12], False)]], bus[1:3]
        if not stretch:                                # SCL exact inside a transaction
            scl_t = bench.trace["scl"]
            ups = [i for i in range(1, len(scl_t)) if scl_t[i] and not scl_t[i - 1]]
            periods = [b - a for a, b in zip(ups, ups[1:])]
            assert periods.count(2 * (30_000_000 // hz)) >= 30, periods[:20]
        task.cancel()


@cocotb.test(skip=SRAM_ONLY)
async def test_spi_target(dut):
    """The chip as an SPI device in modes 0 and 2: an outside host model clocks two frames at
    2.5 MHz; the chip receives the MOSI bytes and answers with queued reply bytes."""
    for mode in (0, 2):
        mosi, sck, cs, miso = 3, 4, 5, 9
        host = await setup(dut, 0, SpiTarget.program, SpiTarget.regs(mosi, cs, miso),
                           **SpiTarget.defines(sck, cs, mode))
        bench = Bench()
        for name, p in (("mosi", mosi), ("sck", sck), ("cs", cs), ("miso", miso)):
            bench.net(name, p, push_pull=True)
        spi = bench.add(SpiHostDevice("sck", "cs", "mosi", "miso", half=12, cpol=mode >> 1))
        task = start_bench(dut, host, bench)
        await host.start(0b0001)
        await ClockCycles(dut.clk, 50)
        for r in (0xC3, 0x5A):
            await host.push(0, r << 24)
        spi.transfer(b"\x12\x34")
        while spi.busy():
            await ClockCycles(dut.clk, 50)
        got = [w & 0xFF for w in await host.drain(0, 2)]
        await host.push(0, 0x81 << 24)
        spi.transfer(b"\x9a")
        while spi.busy():
            await ClockCycles(dut.clk, 50)
        got += [w & 0xFF for w in await host.drain(0, 1)]
        assert got == [0x12, 0x34, 0x9A], got
        assert spi.frames == [(b"\x12\x34", b"\xc3\x5a"), (b"\x9a", b"\x81")], spi.frames
        assert bench.conflicts == 0
        task.cancel()


@cocotb.test(skip=SRAM_ONLY)
async def test_jtag_host(dut):
    """JTAG host at 3 MHz TCK against a TAP model: reset and read the 32-bit IDCODE, IR capture
    value, write and read back an 8-bit user register, and the 1-bit BYPASS delay."""
    tck, tdi, tms, tdo = 9, 10, 11, 3
    host = await setup(dut, 0, JtagHost.program, JtagHost.regs(tck, tdi, tdo), HALF=10)
    bench = Bench()
    for name, p in (("tck", tck), ("tdi", tdi), ("tms", tms), ("tdo", tdo)):
        bench.net(name, p, push_pull=True)
    tap = bench.add(JtagTap("tck", "tms", "tdi", "tdo"))
    task = start_bench(dut, host, bench)
    await host.start(0b0001)

    async def scan(value, n, ir=False, reset=False):
        cycles, idx = JtagHost.scan_seq(value, n, ir)
        if reset:
            cycles = JtagHost.reset_seq() + cycles
            idx = [i + 6 for i in idx]
        words = JtagHost.words(cycles)
        tdo_bits = JtagHost.tdo_bits(await run_cmds(host, 0, [(w, 1) for w in words]))
        return sum(tdo_bits[i] << k for k, i in enumerate(idx))

    assert await scan(0, 32, reset=True) == 0x4BA00477
    assert await scan(JtagTap.IR_USER, 4, ir=True) == 0b0001      # IR capture value
    assert await scan(0xA5, 8) == 0x00 and tap.user == 0xA5
    assert await scan(0x3C, 8) == 0xA5 and tap.user == 0x3C
    await scan(JtagTap.IR_BYPASS, 4, ir=True)
    assert await scan(0b1011, 5) == 0b10110                         # one-bit bypass delay
    assert bench.conflicts == 0 and tap.state == "RTI"
    task.cancel()


@cocotb.test(skip=SRAM_ONLY)
async def test_swd_host(dut):
    """SWD host at 3 MHz against an SW-DP model: line reset + JTAG-to-SWD switch, read DPIDR,
    write and read back CTRL/STAT (ACK and parity both ways), and a FAULT answer. SWDIO is
    released for every turnaround: the bench counts any moment both sides drive it."""
    swclk, swdio = 9, UIO + 2
    host = await setup(dut, 0, SwdHost.program, SwdHost.regs(swclk, swdio), HALF=10)
    bench = Bench()
    bench.net("swclk", swclk, push_pull=True)
    bench.net("swdio", swdio, push_pull=True)
    tgt = bench.add(SwdTarget("swclk", "swdio"))
    task = start_bench(dut, host, bench)
    await host.start(0b0001)
    run = lambda cmds: run_cmds(host, 0, cmds)

    async def ack(ap, rnw, addr):
        res = await run(SwdHost.wr(SwdHost.request(ap, rnw, addr), 8) + SwdHost.rd(4))
        return SwdHost.value(res[0], 4) >> 1

    async def read(addr, ap=0):
        a = await ack(ap, 1, addr)
        if a != SwdHost.OK:
            await run(SwdHost.rd(1) + SwdHost.wr(0, 8))
            return a, None
        d, p = await run(SwdHost.rd(32) + SwdHost.rd(2))
        await run(SwdHost.wr(0, 8))
        assert SwdHost.value(p, 2) & 1 == bin(d).count("1") & 1, "parity"
        return a, d

    await run(SwdHost.connect_cmds())
    assert tgt.mode == "swd"
    assert await read(0x0) == (SwdHost.OK, 0x2BA01477)
    assert await ack(0, 0, 0x4) == SwdHost.OK
    await run(SwdHost.rd(1) + SwdHost.wr(0x50000000, 32) + SwdHost.wr(0, 1) + SwdHost.wr(0, 8))
    assert tgt.ctrl == 0x50000000
    assert await read(0x4) == (SwdHost.OK, 0x50000000)
    assert (await read(0x0, ap=1))[0] == SwdHost.FAULT
    assert await read(0x0) == (SwdHost.OK, 0x2BA01477)
    assert bench.conflicts == 0, "host and target drove SWDIO at the same time"
    task.cancel()


@cocotb.test(skip=SRAM_ONLY)
async def test_ps2_device_and_host(dut):
    """PS/2 at 12.5 kHz, both roles at once. Engine 0 plays a keyboard (makes CLK, odd parity
    from the CRC unit as a 1-bit CRC) and waits while the host side inhibits the bus; engine 1
    listens on the same pins as the PS/2 host. Engine 2 reads a keyboard model on other pins.
    The bus is also decoded independently."""
    half = 2400
    host = await reset(dut)
    d0, c0, d1, c1 = UIO + 0, UIO + 1, UIO + 2, UIO + 3
    await host.load(0, prog(Ps2Device.program, H=half, H2=half // 2))
    await host.config(0, **Ps2Device.regs(d0, c0))
    await host.load(1, prog(Ps2Host.program))
    await host.config(1, **Ps2Host.regs(d0))
    await host.load(2, prog(Ps2Host.program))
    await host.config(2, **Ps2Host.regs(d1))
    bench = Bench()
    for name, p in (("d0", d0), ("c0", c0), ("d1", d1), ("c1", c1)):
        bench.net(name, p)
    bench.add(Script([(0, "c0", 0), (6000, "c0", None)]))     # host inhibits for 6000 clocks
    kbd = bench.add(Ps2Keyboard("c1", "d1", half))
    task = start_bench(dut, host, bench)
    await host.start(0b0111)
    await host.push(0, 0x1C)
    await host.push(0, 0xF0)
    kbd.send(b"\x5a\xe0")
    await ClockCycles(dut.clk, 2 * 11 * 2 * half + 8000)   # two frames, after the inhibit
    got1 = [ps2_word(w) for w in await host.drain(1, 2)]
    got2 = [ps2_word(w) for w in await host.drain(2, 2)]
    assert got1 == [(0x1C, True, True, True), (0xF0, True, True, True)], got1
    assert got2 == [(0x5A, True, True, True), (0xE0, True, True, True)], got2
    assert ps2_decode(bench.trace["c0"], bench.trace["d0"]) == got1
    first_fall = next(i for i in range(6001, len(bench.trace["c0"])) if not bench.trace["c0"][i])
    assert first_fall > 6000, "the device must wait while the host inhibits"
    task.cancel()


@cocotb.test(skip=SRAM_ONLY)
async def test_can_frames(dut):
    """Full CAN 2.0A data frames at 500 kbit/s on a wired-AND bus. Engine 0 transmits (frame
    compiled into a program; CRC-15 from the CRC unit; stuffing from the line coder; ACK slot
    sampled at 75 %). Engine 1 receives (decoder with destuffing, CRC residue from the tap) and
    drives the ACK slot. A CAN node model that does not ACK decodes everything independently,
    then sends a frame of its own that the chip must ACK. With engine 1 stopped, nobody ACKs."""
    bit = 120
    tx_pin, ack_pin = UIO + 0, UIO + 1
    host = await reset(dut)
    await host.load(1, prog(CanRx.program, BIT=bit, L=CanRx.L))
    await host.config(1, **CanRx.regs(tx_pin, ack_pin, bit))
    bench = Bench()
    bench.net("can", [tx_pin, ack_pin])
    node = bench.add(CanNode("can", bit, ack=False))
    task = start_bench(dut, host, bench)
    await host.start(0b0010)
    await ClockCycles(dut.clk, 20 * bit)

    async def chip_send(ident, data, engines):
        await host.load(0, CanTx.program_text(ident, data, bit))
        await host.config(0, **CanTx.regs(tx_pin, tx_pin, bit))
        await host.start(engines | 1, restart_mask=0b0001)
        return (await host.drain(0, 1))[0] & 1 == 0

    async def chip_receive():
        hdr = await host.drain(1, 1)
        return CanRx.unpack(hdr + await host.drain(1, CanRx.words_for(hdr[0]) - 1))

    data = bytes([0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88])
    assert await chip_send(0x123, data, 0b0010), "engine 1 must acknowledge"
    assert await chip_receive() == (0x123, data, True)
    await ClockCycles(dut.clk, 15 * bit)
    node.send(0x7A5, b"\xde\xad")
    while node.busy():
        await ClockCycles(dut.clk, 100)
    assert node.acked == [True], "the chip must acknowledge the node's frame"
    assert await chip_receive() == (0x7A5, b"\xde\xad", True)
    await ClockCycles(dut.clk, 15 * bit)
    assert not await chip_send(0x0F0, b"\x5a", 0b0000), "nobody acknowledges: no ACK"
    await ClockCycles(dut.clk, 15 * bit)
    frames = can_decode(bench.trace["can"], bit)
    assert [(f["id"], f["data"], f["ack"]) for f in frames] == \
        [(0x123, data, True), (0x7A5, b"\xde\xad", True), (0x0F0, b"\x5a", False)], frames
    assert all(f["crc_ok"] and f["stuff_ok"] and f["form_ok"] for f in frames), frames
    assert node.rx == frames
    task.cancel()


@cocotb.test(skip=SRAM_ONLY)
async def test_usb_packets(dut):
    """USB packets at full speed (12 Mbit/s, 5 clocks per bit) and low speed (1.5 Mbit/s) on a
    D+/D- pair: SETUP token (CRC5), DATA0 with an 8-byte setup request (CRC16), ACK
    handshake, and DATA1 of seven 0xFF bytes (forces bit stuffing, including a stuff bit
    after the CRC). An independent decoder checks SYNC, PID check bits, NRZI, destuffing,
    the CRC residuals from the USB specification and a 2-bit SE0 EOP."""
    setup = bytes([0x80, 0x06, 0x00, 0x01, 0x00, 0x00, 0x40, 0x00])   # GET_DESCRIPTOR
    for speed, bit in (("full", 5), ("low", 40)):
        pin = 10
        host = await reset(dut)
        ra, rb = PinRecorder(dut, pin), PinRecorder(dut, pin + 1)
        cocotb.start_soon(ra.run())
        cocotb.start_soon(rb.run())
        for pid, kw in ((0xD, dict(addr=0x15, endp=0xE)), (0x3, dict(data=setup)), (0x2, {}),
                        (0xB, dict(data=b"\xff" * 7))):
            text, width = UsbTx.program_text(bit, pid, **kw)
            await host.write(0x07, 0)                      # stop the engine before reloading
            await host.load(0, text)
            await host.config(0, **UsbTx.regs(pin, bit, width))
            await host.start(0b0001)
            await host.drain(0, 1)
        ra.running = rb.running = False
        dp, dm = (ra.samples, rb.samples) if speed == "full" else (rb.samples, ra.samples)
        pk = usb_decode(dp, dm, bit, low_speed=speed == "low")
        assert [p["name"] for p in pk] == ["SETUP", "DATA0", "ACK", "DATA1"], pk
        assert (pk[0]["addr"], pk[0]["endp"]) == (0x15, 0xE)
        assert pk[1]["data"] == setup and pk[3]["data"] == b"\xff" * 7
        assert all(p["pid_ok"] and p["stuff_ok"] and p["crc_ok"] is not False for p in pk), pk
        assert all(p["eop_bits"] == 2.0 for p in pk), [p["eop_bits"] for p in pk]
        runs, k = [], 1                     # every J/K run inside a packet: whole bit times
        for i in range(1, len(dp)):
            if (dp[i], dm[i]) != (dp[i - 1], dm[i - 1]):
                runs.append(((dp[i - 1], dm[i - 1]), k))
                k = 1
            else:
                k += 1
        inside = [n for (lv, n), (plv, _) in zip(runs[1:], runs) if lv[0] != lv[1] and plv[0] != plv[1]]
        assert inside and all(n % bit == 0 for n in inside), runs[:20]


@cocotb.test(skip=SRAM_ONLY)
async def test_10base_t_frame(dut):
    """A minimum-size 10BASE-T frame (ARP-type, padded to 64 bytes) at 10 Mbit/s: Manchester
    from the line coder at 3 clocks per chip, preamble + SFD, FCS from the CRC unit, TP_IDL,
    then 100 ns link pulses. Checked by an independent decoder with zlib's CRC-32."""
    pin = 10
    body = EthTx.frame_bytes(b"\xff" * 6, b"\x02\x00\x00\x00\x00\x01", 0x0806, b"tessera says hi")
    host = await reset(dut)
    rp, rn = PinRecorder(dut, pin), PinRecorder(dut, pin + 1)
    cocotb.start_soon(rp.run())
    cocotb.start_soon(rn.run())
    await host.load(0, EthTx.program_text(body, nlp_interval=16_000))
    await host.config(0, **EthTx.regs(pin))
    await host.start(0b0001)
    await host.drain(0, 1)
    await ClockCycles(dut.clk, 40_000)
    rp.running = rn.running = False
    frames, pulses = eth_decode(rp.samples, rn.samples)
    assert len(frames) == 1, frames
    f = frames[0]
    assert f["preamble_ok"] and f["fcs_ok"], f
    assert f["frame"][:-4] == body
    assert f["tp_idl_bits"] == 2.5, f["tp_idl_bits"]
    assert len(pulses) >= 2 and all(w == 6 for _, w in pulses), pulses
