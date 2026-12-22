# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
#
# The chip as a USB low-speed mouse on the Verilog, host port silent after the set-up: a USB
# host model written from the specification (tessera.devices.UsbHostController) resets the bus,
# enumerates the device with the requests Linux makes, and polls it. More scenarios (clock
# offset, packet gaps, other devices on the bus) run on the chip model in
# sdk/tests/test_usb_device.py.

import os

import cocotb
from cocotb.triggers import ClockCycles

from tessera_host import prog, reset, start_bench

from tessera.bench import Bench
from tessera.devices import UsbHostController
from tessera.protocols import UsbDevice
from tessera.regs import R_IMEM_ADDR, R_IMEM_DATA, R_LINK

SRAM_ONLY = os.environ.get("FLOP") == "yes"
UIO0, UIO1 = 16, 17
BIT = 40


async def load_data(host, eng, word, data):
    data = bytes(data) + b"\0" * (-len(data) % 4)
    await host.write(R_IMEM_ADDR, eng << 8 | word)
    for k in range(0, len(data), 4):
        await host.write(R_IMEM_DATA, int.from_bytes(data[k:k + 4], "little"))


async def setup(dut, eng):
    host = await reset(dut)
    req = UsbDevice.mouse()
    tab = UsbDevice.END - 2 * len(req)
    words = await host.load(eng, prog(UsbDevice.program, BIT=BIT, TAB=tab))
    for word, data in UsbDevice.image(req, len(words)):
        await load_data(host, eng, word, data)
    await host.config(eng, **UsbDevice.regs(UIO0, BIT))
    bench = Bench()
    bench.net("dm", UIO0, pull=1, push_pull=True)
    bench.net("dp", UIO1, pull=0, push_pull=True)
    far = bench.add(UsbHostController("dp", "dm", BIT))
    return host, bench, far


async def run(dut, far, script):
    far.run(script)
    while far.busy():
        await ClockCycles(dut.clk, 500)
    if far.error:
        raise far.error
    return far.result


def check(got):
    want = UsbDevice.mouse()
    assert got["device8"] == got["device"] == want[0x80, 6, 0x0100]
    assert got["config"] == want[0x80, 6, 0x0200]
    assert got["report"] == UsbDevice.MOUSE_REPORT
    assert got["product"] == "Tessera" and got["qualifier"] == "STALL"


@cocotb.test(skip=SRAM_ONLY)
async def test_usb_mouse_enumerates_no_host(dut):
    """Engine 1 is the USB device and engine 2 plays the mouse's path from memory over an engine
    link; the host port is silent. Then the host damages an ACK and a token: the report is
    repeated, not lost."""
    host, bench, far = await setup(dut, 1)
    path = [(0, 10, 0), (1, 0, 10), (0, -10, 0), (0, 0, -10)]
    await host.load(2, prog("standalone/player.tas", COUNT=len(path), SCRIPT=64, PERIOD=1))
    await load_data(host, 2, 64, b"".join(UsbDevice.report_word(*m).to_bytes(4, "little") for m in path))
    await host.write(R_LINK, 2 << 4)                       # engine 2's results go to engine 1
    task = start_bench(dut, host, bench)
    await host.start(0b110)
    check(await run(dut, far, lambda h: h.enumerate()))
    kinds = []

    def corrupt(kind):
        kinds.append(kind)
        return len(kinds) in (2, 3)                        # the first ACK, then the next token

    far.corrupt = corrupt

    def polls(h):
        out = []
        while len(out) < 4:
            r = yield from h.interrupt_in(1)
            if r:
                out.append(r)
            yield from h.idle(60)
        return out
    got = await run(dut, far, polls)
    task.kill()
    assert got == [UsbDevice.report_word(*m).to_bytes(4, "little")[:3] for m in path], got
    assert kinds[:5] == ["IN", "ACK", "IN", "IN", "ACK"], kinds
    assert bench.conflicts == 0
    # USB 2.0, 7.1.18.1: 2 to 6.5 bit times from the end of the host's packet
    assert 2 <= min(far.turnaround) and max(far.turnaround) <= 6.5
