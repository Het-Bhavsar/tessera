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
from tessera.decode import (can_decode, eth_decode, i2c_decode, ps2_decode, ps2_host_commands,
                            ps2_word, usb_decode)
from tessera.devices import (CanNode, I2cDevice, JtagTap, Ps2Keyboard, Script, SpiHostDevice,
                             SwdTarget, UsbHostDevice, EthPhy)
from tessera.protocols import (CanRx, CanTx, I2cBus, JtagHost, Ps2Device, Ps2Host, SpiTarget,
                               SwdHost, UsbTx, UsbRx, EthTx, EthRx)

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


setup_engine = setup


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
    """The chip as an SPI device in modes 0, 1, 2 and 3: an outside host model clocks two frames
    at 2.5 MHz; the chip receives the MOSI bytes and answers with queued reply bytes."""
    for mode in (0, 1, 2, 3):
        mosi, sck, cs, miso = 3, 4, 5, 9
        host = await setup(dut, 0, SpiTarget.program_for(mode), SpiTarget.regs(mosi, cs, miso),
                           **SpiTarget.defines(sck, cs, mode))
        bench = Bench()
        for name, p in (("mosi", mosi), ("sck", sck), ("cs", cs), ("miso", miso)):
            bench.net(name, p, push_pull=True)
        spi = bench.add(SpiHostDevice("sck", "cs", "mosi", "miso", half=12, cpol=mode >> 1,
                                      cpha=mode & 1))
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
    listens on the same pins as the PS/2 host. Engine 2 is the host of a keyboard model on other
    pins: it reads two scan codes, then sends the set-LEDs command (0xED, 0x02); the keyboard
    clocks each byte in, acknowledges it and answers 0xFA. Both directions are also decoded
    independently."""
    half = 2400
    host = await reset(dut)
    d0, c0, d1, c1 = UIO + 0, UIO + 1, UIO + 2, UIO + 3
    await host.load(0, prog(Ps2Device.program, H=half, H2=half // 2))
    await host.config(0, **Ps2Device.regs(d0, c0))
    await host.load(1, prog(Ps2Host.program, INH=Ps2Host.INH))
    await host.config(1, **Ps2Host.regs(d0))
    await host.load(2, prog(Ps2Host.program, INH=Ps2Host.INH))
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
    replies = []
    for cmd in (0xED, 0x02):                                  # set LEDs: caps lock on
        await host.push(2, cmd)
        await ClockCycles(dut.clk, 6600 + 12 * 2 * half + 11 * 2 * half + 4000)
        replies += [ps2_word(w) for w in await host.drain(2, 1)]
    assert replies == [(0xFA, True, True, True)] * 2, replies
    assert kbd.commands == [(0xED, True, True), (0x02, True, True)], kbd.commands
    assert ps2_host_commands(bench.trace["c1"], bench.trace["d1"]) == \
        [(0xED, True, True, True), (0x02, True, True, True)]
    assert ps2_decode(bench.trace["c1"], bench.trace["d1"]) == got2 + replies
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


@cocotb.test(skip=SRAM_ONLY)
async def test_can_arbitration_full_frames(dut):
    """Two engines start full CAN frames on the same clock (ID 0x123 and 0x122). Each checks
    every recessive bit it sends during SOF, ID and RTR (stuff bits included); the one that
    reads dominant (0x123) stops driving at once, waits for the bus to go idle (ACK delimiter,
    EOF and intermission) and sends again. Engine 2 receives and acknowledges both frames; an
    independent decoder sees two clean, acknowledged frames in priority order."""
    bit = 120
    p0, p1, p2 = UIO + 0, UIO + 1, UIO + 2
    host = await reset(dut)
    await host.load(2, prog(CanRx.program, BIT=bit, L=CanRx.L))
    await host.config(2, **CanRx.regs(p0, p2, bit))
    for eng, ident, data, pin in ((0, 0x123, b"\xaa", p0), (1, 0x122, b"\x55\x01", p1)):
        await host.load(eng, CanTx.program_text(ident, data, bit))
        await host.config(eng, **CanTx.regs(pin, pin, bit))
    bench = Bench()
    bench.net("can", [p0, p1, p2])
    node = bench.add(CanNode("can", bit, ack=False))
    task = start_bench(dut, host, bench)
    await host.start(0b0111)
    w = {0: [], 1: [], 2: []}
    for _ in range(400):
        for e in (2, 0, 1):
            if await host.rx_count(e):
                w[e].append(await host.pop(e))
        if all(w[e] and w[e][-1] != 2 for e in (0, 1)) and len(w[2]) >= 6:
            break
    assert w[0] == [2, 0], f"0x123 loses once, then is acknowledged: {w[0]}"
    assert w[1] == [0], f"0x122 wins and is acknowledged: {w[1]}"
    got, rest = [], w[2]
    while rest:
        n = CanRx.words_for(rest[0])
        got.append(CanRx.unpack(rest[:n]))
        rest = rest[n:]
    assert got == [(0x122, b"\x55\x01", True), (0x123, b"\xaa", True)], got
    await ClockCycles(dut.clk, 15 * bit)
    frames = can_decode(bench.trace["can"], bit)
    assert [(f["id"], f["ack"], f["crc_ok"], f["stuff_ok"], f["form_ok"]) for f in frames] == \
        [(0x122, True, True, True, True), (0x123, True, True, True, True)], frames
    assert node.rx == frames
    task.cancel()


async def usb_receive(host, eng):
    words = []
    while True:
        w = (await host.drain(eng, 1))[0]
        words.append(w)
        if w == 0 or UsbRx.word_bytes(w)[1]:
            return UsbRx.parse(words)


@cocotb.test(skip=SRAM_ONLY)
async def test_usb_receive(dut):
    """USB receive at full and low speed: a USB host model (written from the specification)
    sends SETUP, DATA0 with a GET_DESCRIPTOR request, ACK and an empty DATA1; the chip's line
    decoder undoes NRZI and stuffing with clock recovery, the engine frames the packet on the
    decoder's end of frame. Then, at full speed, engine 1 transmits OUT / DATA0 / NAK through
    the board back into engine 0 (chip to chip)."""
    setup = bytes([0x80, 0x06, 0x00, 0x01, 0x00, 0x00, 0x40, 0x00])
    for speed, low, bit in (("full", False, 5), ("low", True, 40)):
        dp, dm = 3, 4
        pin = dm if low else dp
        host = await setup_engine(dut, 0, UsbRx.program, UsbRx.regs(pin, bit), TAIL=4 * bit)
        bench = Bench()
        bench.net("dp", dp, push_pull=True)
        bench.net("dm", dm, push_pull=True)
        usb = bench.add(UsbHostDevice("dp", "dm", bit, low_speed=low, gap=20))
        task = start_bench(dut, host, bench)
        await host.start(0b0001)
        await ClockCycles(dut.clk, 20 * bit)
        got = []
        for args in ((0xD, 0x15, 0xE, None), (0x3, None, None, setup), (0x2, None, None, None),
                     (0xB, None, None, b"")):
            usb.send(*args)
            got.append(await usb_receive(host, 0))
        assert [(p["name"], p["pid_ok"], p["crc_ok"]) for p in got] == \
            [("SETUP", True, True), ("DATA0", True, True), ("ACK", True, None), ("DATA1", True, True)], got
        assert (got[0]["addr"], got[0]["endp"]) == (0x15, 0xE)
        assert got[1]["data"] == setup and got[3]["data"] == b""
        if not low:
            # a full-speed maximum packet (64 data bytes, 23 words) streams through the 16-word
            # RX FIFO while the host reads it over SPI
            big = bytes((7 * i + 3) & 0xFF for i in range(64))
            usb.send(0x3, None, None, big)
            p = await usb_receive(host, 0)
            assert (p["name"], p["pid_ok"], p["crc_ok"], p["data"]) == ("DATA0", True, True, big), p
        task.cancel()
    # chip to chip at full speed: uo pins 10/11 looped to ui 3/4 on the board
    bit, p = 5, 10
    host = await setup_engine(dut, 0, UsbRx.program, UsbRx.regs(3, bit), TAIL=4 * bit)
    bench = Bench()
    bench.net("a", [p, 3])
    bench.net("b", [p + 1, 4])
    task = start_bench(dut, host, bench)
    await host.start(0b0001)
    got = []
    for pid, kw in ((0x1, dict(addr=0x3A, endp=0xA)), (0x3, dict(data=bytes(range(1, 9)))), (0xA, {})):
        text, width = UsbTx.program_text(bit, pid, **kw)
        await host.write(0x07, 0b0001)                     # stop engine 1 before reloading
        await host.load(1, text)
        await host.config(1, **UsbTx.regs(p, bit, width))
        await host.start(0b0011, restart_mask=0b0010)
        got.append(await usb_receive(host, 0))
        await host.drain(1, 1)
    assert [(x["name"], x["crc_ok"]) for x in got] == [("OUT", True), ("DATA0", True), ("NAK", None)], got
    assert (got[0]["addr"], got[0]["endp"], got[1]["data"]) == (0x3A, 0xA, bytes(range(1, 9)))
    task.cancel()


async def eth_receive_whole(host, eng):
    words = []
    while not EthRx.whole_done(words):
        words += await host.drain(eng, 1)
        assert len(words) < 700, "no end of frame"
    return EthRx.unpack_whole(words)


@cocotb.test(skip=SRAM_ONLY)
async def test_10base_t_whole_frames_quad(dut):
    """Whole 10BASE-T frames over the quad host link (VERSION 5): eth/rx_full.tas streams every
    byte, 3 per word, through the 16-word RX FIFO while the host reads on 4 lanes (~104 clocks
    per word against one word every ~144 clocks on the wire). Minimum and maximum size frames
    (1,518 bytes with FCS) and a corrupted FCS, checked against the PHY model's bytes."""
    rd = 3
    host = await setup_engine(dut, 0, EthRx.program_whole, EthRx.regs(rd))
    await host.set_quad(True)
    bench = Bench()
    bench.net("rd", rd, push_pull=True)
    phy = bench.add(EthPhy("rd"))
    task = start_bench(dut, host, bench)
    await host.start(0b0001)
    small = EthTx.frame_bytes(b"\x02\x11\x22\x33\x44\x55", b"\x02\x00\x00\x00\x00\x01", 0x0800,
                              bytes(range(46)))
    big = EthTx.frame_bytes(b"\xff" * 6, b"\x02\xaa\xbb\xcc\xdd\xee", 0x0800,
                            bytes((7 * i + 1) & 0xFF for i in range(1500)))
    for frame, bad in ((small, False), (big, False), (small, True)):
        phy.send(frame, corrupt=bad)
        r = await eth_receive_whole(host, 0)
        assert (r["length"], r["fcs_ok"]) == (len(frame) + 4, not bad), (len(frame), r["length"])
        assert r["head"][:len(frame)] == frame
    task.cancel()


@cocotb.test(skip=SRAM_ONLY)
async def test_10base_t_receive(dut):
    """10BASE-T receive (logic level): a PHY model sends a 64-byte frame, the same frame with one
    FCS bit flipped, and a 618-byte frame; the line decoder recovers Manchester at 3 clocks per
    chip, the engine finds the SFD, feeds every byte to the CRC unit and reports the first 64
    bytes (16 words in the RX FIFO), the length and the CRC residue. Then engine 1's transmitter is looped back into
    engine 0 through the board (chip to chip)."""
    rd = 3
    host = await setup_engine(dut, 0, EthRx.program, EthRx.regs(rd))
    bench = Bench()
    bench.net("rd", rd, push_pull=True)
    phy = bench.add(EthPhy("rd"))
    task = start_bench(dut, host, bench)
    await host.start(0b0001)
    small = EthTx.frame_bytes(b"\x02\x11\x22\x33\x44\x55", b"\x02\x00\x00\x00\x00\x01", 0x0800,
                              bytes(range(46)))
    big = EthTx.frame_bytes(b"\xff" * 6, b"\x02\xaa\xbb\xcc\xdd\xee", 0x86DD, bytes(range(200)) * 3)
    got = []
    for frame, bad in ((small, False), (small, True), (big, False)):
        phy.send(frame, corrupt=bad)
        got.append(EthRx.unpack(await host.drain(0, EthRx.WORDS + 2)))
    assert [(g["dst"], g["length"], g["fcs_ok"]) for g in got] == [
        (small[:6], 64, True), (small[:6], 64, False), (big[:6], len(big) + 4, True)], got
    assert got[0]["head"][:60] == small and got[2]["head"] == big[:64]
    assert (got[2]["src"], got[2]["ethertype"]) == (big[6:12], 0x86DD)
    task.cancel()
    # RD+ and RD- swapped: the line is upside down and rests high; configuration only
    host = await setup_engine(dut, 0, EthRx.program, EthRx.regs(rd, inverted=True))
    bench = Bench()
    bench.net("rd", rd, push_pull=True)
    phy = bench.add(EthPhy("rd", inverted=True))
    task = start_bench(dut, host, bench)
    await host.start(0b0001)
    for frame, bad in ((small, False), (big, True), (small, False)):
        phy.send(frame, corrupt=bad)
        r = EthRx.unpack(await host.drain(0, EthRx.WORDS + 2))
        assert (r["length"], r["fcs_ok"], r["head"][:60]) == (len(frame) + 4, not bad, frame[:60]), r
    task.cancel()
    # chip to chip: TD+ (uo 10) looped to RD (ui 3)
    host = await setup_engine(dut, 0, EthRx.program, EthRx.regs(rd))
    bench = Bench()
    bench.net("p", [10, rd])
    task = start_bench(dut, host, bench)
    body = EthTx.frame_bytes(b"\x02\x11\x22\x33\x44\x55", b"\x02\x00\x00\x00\x00\x01", 0x0806,
                             b"tessera")
    await host.load(1, EthTx.program_text(body, nlp_interval=16_000))
    await host.config(1, **EthTx.regs(10))
    await host.start(0b0011)
    r = EthRx.unpack(await host.drain(0, EthRx.WORDS + 2))
    assert (r["dst"], r["length"], r["fcs_ok"]) == (body[:6], 64, True), r
    assert r["head"][:len(body)] == body
    task.cancel()
