# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Protocols the chip answers or receives, over the four jumpers of spi.py and the pull-up on uio[0].

    python jumpers.py --port /dev/ttyACM0 --mhz 60
    python jumpers.py --model                   # chip model (CI)

Wires: pins 5-11 (uo[1] to ui[5]), 6-12 (uo[2] to ui[6]), 24-14 (uo[3] to ui[7]), 13-25 (uo[4] to uio[3]),
and 4.7 kOhm from pin 31 (uio[0]) to 3.3 V.

Checks, then writes jumpers_report.md:
  SPI flash      one engine is the flash (ID and 768 bytes), another reads it
  USB            packets of every kind at low and full speed, received and their CRCs checked
  LIN            frames published, and answers of a second engine on the same open-drain wire
  Modbus RTU     the request heard back, then answers built here with a separate CRC; a wrong CRC must be seen
  DALI           queries with an answer, and one with none
  DHT22          readings from a waveform written out here from the format
On the model LIN, DALI and DHT22 run faster than on a real wire.
Both ends are ours, so this proves pins and programs, not another maker's part."""

import argparse
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "bringup")]

import smoke  # noqa: E402  (also puts the SDK on the path)
from smoke import check, clear  # noqa: E402
from tessera import Tessera, TesseraError  # noqa: E402
from tessera.devices import crc16_modbus_ref, lin_checksum_ref, lin_pid_ref  # noqa: E402
from tessera.protocols import (Dali, Dht22, LinMaster, LineTx, Modbus, SpiFlash, SpiHost, UartTx,  # noqa: E402
                               UsbRx, UsbTx)
from tessera.regs import ui, uio, uo  # noqa: E402

WIRE = uio(0)                                   # the pin with the pull-up
LONG = 80_000


def words_of(bits):
    bits = bits + [1] * (-len(bits) % 32)
    return [sum(b << i for i, b in enumerate(bits[w:w + 32])) for w in range(0, len(bits), 32)]


def tally(name, n, one, what):
    """Run one(k) n times; it returns (ok, detail). Keeps the first failure."""
    good, note = 0, ""
    for k in range(n):
        try:
            ok, detail = one(k)
        except TesseraError as e:
            ok, detail = False, f"stopped: {e}"
        good += ok
        if not ok and not note:
            note = f"; first bad one: {detail}"
    check(name, good == n, f"{good} of {n} {what}{note}")


def flash(dev, rng, n):
    clear(dev, 0, 1, 2)
    dev.gpio(out=1 << uo(1))                    # CS_N high
    data = rng.randbytes(768)
    SpiFlash(dev, 1, ui(6), uo(4), ui(5), contents=data)
    host = SpiHost(dev, 0, mosi=uo(2), sck=uo(3), miso=uio(3), hz=1_875_000)

    def frame(sent):
        dev.gpio(out=0)
        got = host.transfer(sent)
        dev.gpio(out=1 << uo(1))
        return got

    got = frame(b"\x9f\0\0\0")[1:]
    check("SPI flash: ID", got == b"\xef\x40\x10", got.hex())

    def one(_):
        size = rng.randint(1, 16)
        at = rng.randrange(768 - size)
        got = frame(b"\x03" + (256 + at).to_bytes(3, "big") + bytes(size))[4:]
        return got == data[at:at + size], f"{size} bytes at {256 + at}: {got.hex()}, not {data[at:at + size].hex()}"
    tally("SPI flash: reads", n, one, "reads of 1 to 16 bytes right")


def usb(dev, rng, n, speed):
    clear(dev, 0, 1, 2)
    dev.gpio(out=1 << uo(1))                    # J
    rx = UsbRx(dev, 0, ui(5), speed=speed)
    tx = UsbTx(dev, 1, uo(1), speed=speed)

    tx.handshake()                              # the line leaves its first state here: not counted
    dev.wait(40 * tx.bit)
    while dev.status(0)["rx_count"]:
        dev.pop(0)

    def one(k):
        kind = k % 3
        if kind == 0:
            name, addr, endp = rng.choice(["OUT", "IN", "SETUP"]), rng.randrange(128), rng.randrange(16)
            tx.token(name, addr, endp)
            want = dict(name=name, addr=addr, endp=endp, crc_ok=True)
        elif kind == 1:
            data = rng.randbytes(rng.randint(0, 8))
            tx.data(data)
            want = dict(name="DATA0", data=data, crc_ok=True)
        else:
            name = rng.choice(["ACK", "NAK", "STALL"])
            tx.handshake(name)
            want = dict(name=name, pid_ok=True)
        got = rx.receive(tries=LONG)
        return all(got.get(f) == v for f, v in want.items()), f"{want} came as {got}"
    tally(f"USB {speed} speed, received", n, one, "packets right (tokens, data, handshakes)")


def on_wire(dev, drv, program, **defines):
    """Run a program written for an output-only pin on the open-drain wire: turn the pin's output on first."""
    import tessera.asm
    path = os.path.join(os.path.dirname(tessera.asm.__file__), "programs", program)
    dev.stop(1 << drv.eng)
    with open(path) as f:
        dev.load(drv.eng, "        set pindirs, 1\n" + f.read(), **defines)
    dev.configure(drv.eng, od=1 << WIRE)
    drv._start()


def lin(dev, rng, n, baud):
    clear(dev, 0, 1, 2)
    m = LinMaster(dev, 1, 0, WIRE, WIRE, baud=baud)
    on_wire(dev, m, m.program, **m.defines(dev.clocks(baud)))
    slave = UartTx(dev, 2, WIRE, baud=baud)
    on_wire(dev, slave, "uart/tx.tas", BIT=dev.clocks(baud))
    bit = dev.clocks(baud)

    def publish(_):
        ident, data = rng.randrange(60), rng.randbytes(rng.randint(1, 8))
        got = m.publish(ident, data)
        return got == (ident, data, True), f"{(ident, data.hex())} came as {got}"
    tally("LIN, frames published", n, publish, "frames heard right on the wire")

    def answer(_):
        ident, data = rng.randrange(60), rng.randbytes(rng.randint(1, 8))
        dev.push_all(1, m.words(ident))
        dev.wait(40 * bit)                      # break, sync and identifier are 34 bit times
        dev.push_all(slave.eng, list(data + bytes([lin_checksum_ref(data, lin_pid_ref(ident))])))
        got = m.parse(dev.drain(0, len(data) + 4, tries=LONG))
        return got == (ident, data, True), f"{(ident, data.hex())} came as {got}"
    tally("LIN, answers of a second engine", n, answer, "answers right, same open-drain wire")


def modbus(dev, rng, n):
    clear(dev, 0, 1, 2)
    dev.gpio(out=1 << uo(1) | 1 << uo(2))       # both lines at rest
    Modbus(dev, 1, 0, uo(1), ui(5))             # engine 0 listens: only it can hold a whole frame

    def heard(_):
        req = rng.randbytes(rng.randint(2, 12))
        dev.push_all(1, Modbus.words(req))
        got = Modbus.parse(until_end(dev, 0))
        return got == (req, True), f"{req.hex()} came as {got}"
    tally("Modbus RTU, requests heard back", n, heard, "right with their CRC")

    clear(dev, 0, 1, 2)
    unit = UartTx(dev, 2, uo(2), baud=115200)   # first, so that its line is at rest when the receiver starts
    dev.wait(20_000)
    Modbus(dev, 1, 0, uo(1), ui(6))

    def answer(k):
        regs, bad = [rng.randrange(1 << 16) for _ in range(rng.randint(1, 5))], k % 4 == 3
        body = bytes([17, 3, 2 * len(regs)]) + b"".join(r.to_bytes(2, "big") for r in regs)
        crc = crc16_modbus_ref(body) ^ (bad << rng.randrange(16))
        dev.push_all(1, Modbus.words(bytes([17, 3, 0, 0, 0, len(regs)])))
        dev.wait(100 * dev.clocks(115200))      # the request is 88 bit times
        dev.push_all(unit.eng, list(body + crc.to_bytes(2, "little")))
        got, ok = Modbus.parse(until_end(dev, 0))
        return (got, ok) == (body, not bad), f"{body.hex()}, CRC {'wrong' if bad else 'right'}, came as {got.hex()}, {ok}"
    tally("Modbus RTU, answers", n, answer, "right; every fourth had one CRC bit wrong and was seen as bad")


def until_end(dev, eng):
    got = []
    while not got or got[-1] < 0x100:
        got += dev.drain(eng, 1, tries=LONG)
    return got


def dali(dev, rng, n, scale):
    clear(dev, 0, 1, 2)
    dev.gpio(out=1 << uo(1) | 1 << uo(2))
    bus = Dali(dev, 0, uo(1), ui(6), time_scale=scale)
    gear = LineTx(dev, 1, uo(2), code="nrz", chip_clocks=bus.te, idle=1)
    gear._start()

    def query(_):
        level = rng.randrange(256)
        chips = [0, 1]
        for i in range(7, -1, -1):
            chips += [0, 1] if level >> i & 1 else [1, 0]
        dev.wait(24 * bus.te)                   # the program rests the bus 23 half bits before it sends
        dev.push(0, bus.word(rng.randrange(64) << 1 | 1, 0xA0, True))
        dev.wait(48 * bus.te)                   # the query is 34 half bits, the answer 14 to 44 half bits later
        dev.push_all(1, words_of(chips))
        got = bus.answer(dev.drain(0, 1, tries=LONG)[0])
        return got == level, f"{level} came as {got}"
    tally("DALI, queries answered", n, query, "answers right")
    got = bus.query(5, 0xA0)
    check("DALI, no answer", got is None, f"reported as {got}")


def dht(dev, rng, n, scale):
    clear(dev, 0, 1, 2)
    host = Dht22(dev, 0, WIRE, scale=scale)
    LineTx(dev, 1, WIRE, code="nrz", chip_clocks=round(dev.clock_hz * 10e-6 / scale), idle=1)
    dev.configure(1, od=1 << WIRE)
    dev.start(dev.enabled | 2, restart_mask=2)

    def reading(_):
        hum, temp = rng.randrange(1000), rng.randrange(-400, 800)
        b = hum.to_bytes(2, "big") + (abs(temp) | (temp < 0) << 15).to_bytes(2, "big")
        wave = [1] * 4 + [0] * 8 + [1] * 8      # the answer, 80 us low and 80 us high, then 40 bits
        for byte in b + bytes([sum(b) & 0xFF]):
            for i in range(7, -1, -1):
                wave += [0] * 5 + [1] * (7 if byte >> i & 1 else 3)
        dev.push(0, 0)
        dev.wait(round(dev.clock_hz * 2.5e-3 / scale))  # the start pulse is 2 ms in this program
        dev.push_all(1, words_of(wave + [0] * 5))
        got = host.parse(dev.drain(0, 2, tries=LONG))
        return got == (hum / 10, temp / 10, True), f"{hum / 10} %, {temp / 10} C came as {got}"
    tally("DHT22", n, reading, "readings right")


def main():
    tests = dict(flash=lambda d, r, q: flash(d, r, 4 if q else 200),
                 usb=lambda d, r, q: [usb(d, r, 6 if q else 1000, s) for s in ("low", "full")],
                 lin=lambda d, r, q: lin(d, r, *((3, 400_000) if q else (50, 19_200))), modbus=lambda d, r, q: modbus(d, r, 4 if q else 100),
                 dali=lambda d, r, q: dali(d, r, *((3, 20) if q else (30, 1))), dht=lambda d, r, q: dht(d, r, *((3, 10) if q else (50, 1))))
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port")
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--mhz", type=float, default=60.0)
    ap.add_argument("--only", nargs="*", choices=list(tests), default=list(tests))
    ap.add_argument("--report", default="jumpers_report.md")
    a = ap.parse_args()
    if not a.model and not a.port:
        ap.error("give --port or --model")
    if a.model:
        from tessera.bench import Bench, attach_model
        dev = Tessera()
        b = attach_model(Bench(), dev.model)
        for name, pins in (("j5", [uo(1), ui(5)]), ("j6", [uo(2), ui(6)]), ("j24", [uo(3), ui(7)]),
                           ("j13", [uo(4), uio(3)])):
            b.net(name, pins, push_pull=True)
        b.net("wire", WIRE, pull=1)
    else:
        dev = Tessera.serial(a.port, clock_hz=int(a.mhz * 1e6), spi_hz=6_000_000)
    for name in a.only:
        tests[name](dev, random.Random(1), a.model)
    clear(dev, 0, 1, 2)
    smoke.report(a.report, "Protocols over the jumpers")
    sys.exit(0 if all(ok for _, ok, _ in smoke.results) else 1)


if __name__ == "__main__":
    main()
