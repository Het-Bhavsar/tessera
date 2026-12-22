# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""The SDK -> Pico 2 bridge -> SPI path, on a PC: SerialTransport sends its line protocol to
the bridge firmware's own command handler (host/pico2-bridge/bridge.c, built natively with
model_link.c), whose SPI frames are decoded here into register accesses on the Python chip
model, status byte included. Then a UART loopback runs through it: program loading (B), pushes
(P) and drains (D) that rely on the status byte for flow control."""

import ctypes
import os
import random
import shutil
import subprocess

import pytest

from tessera import Tessera
from tessera.bench import Bench, attach_model
from tessera.devices import FifthWrite, MemoryPart, SmallPage, StuckPointer, WeakBit
from tessera.protocols import UartRx, UartTx
from tessera.regs import ui, uo
from tessera.transport import ModelTransport, SerialTransport

BRIDGE = os.path.join(os.path.dirname(__file__), "..", "..", "host", "pico2-bridge")


class BridgeLink:
    """A serial port whose far end is the bridge's command handler; SPI frames it sends come
    back here and go to the chip model, one 5-byte register frame at a time."""

    def __init__(self, exe, model_t):
        self.p = subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.m, self.frames = model_t, 0

    def write(self, data):
        self.p.stdin.write(data.decode())
        self.p.stdin.flush()

    def readline(self):
        while True:
            line = self.p.stdout.readline()
            if line.startswith("= "):
                return (line[2:]).encode()
            assert line.startswith("F "), line
            tx = bytes.fromhex(line[2:].strip())
            self.frames += 1
            addr, value = tx[0] & 0x7F, int.from_bytes(tx[1:5], "big")
            st = bytes([self.m.model.status_byte()])     # host SPI v2: on MISO during byte 0
            if tx[0] & 0x80:
                self.m.write(addr, value)
                rx = st + bytes(4)
            else:
                rx = st + self.m.read(addr).to_bytes(4, "big")
            self.p.stdin.write("S " + rx.hex() + "\n")
            self.p.stdin.flush()

    def close(self):
        self.p.stdin.close()
        self.p.wait()


class LinkedTransport(SerialTransport):
    def __init__(self, link, model_t):
        super().__init__(None, ser=link)
        self.m = model_t

    def wait_clocks(self, n):
        self.m.model.tick(int(n))


@pytest.mark.skipif(shutil.which("cc") is None, reason="needs a C compiler")
def test_sdk_through_bridge_firmware(tmp_path):
    exe = str(tmp_path / "model_link")
    subprocess.check_call(["cc", "-O2", "-o", exe, os.path.join(BRIDGE, "model_link.c"),
                           os.path.join(BRIDGE, "bridge.c")])
    mt = ModelTransport()
    link = BridgeLink(exe, mt)
    dev = Tessera(LinkedTransport(link, mt))
    assert dev.info()["id"] == "TES1"
    b = attach_model(Bench(), mt.model)
    b.net("line", [uo(1), ui(3)], push_pull=True)
    tx = UartTx(dev, 0, uo(1), baud=1_000_000)          # first: the line idles high
    rx = UartRx(dev, 1, ui(3), baud=1_000_000)
    for chunk in (b"Tes", b"ser", b"a!"):                # 3 bytes fit the RX side (FIFO + ISR)
        tx.write(chunk)
        assert rx.read(len(chunk)) == chunk
    assert link.frames > 50
    # longer than one bridge burst (128 words): the echo loop sits past word 200
    words = dev.load(2, " mov x, y\n" * 200 + "top: pull block\n mov isr, osr\n push block\n jmp top")
    assert len(words) > 200
    dev.start(0b111, restart_mask=0b100)
    dev.push(2, 0xC0DE)
    assert dev.drain(2, 1) == [0xC0DE]
    link.close()


@pytest.mark.skipif(shutil.which("cc") is None, reason="needs a C compiler")
def test_the_picos_faulty_memories_match_the_python_ones(tmp_path):
    lib = str(tmp_path / "mem.so")
    subprocess.check_call(["cc", "-O2", "-shared", "-fPIC", "-o", lib]
                          + [os.path.join(BRIDGE, f) for f in ("i2c_mem.c", "model_link.c", "bridge.c")])
    c = ctypes.CDLL(lib)
    rng = random.Random(1)
    for fault, cls in enumerate((MemoryPart, SmallPage, StuckPointer, FifthWrite, WeakBit)):
        part, differs = cls(), 0
        good = MemoryPart()
        c.mem_reset(fault)
        for _ in range(3000):
            read = rng.random() < 0.4
            part.start(read)
            good.start(read)
            for k in range(rng.randint(1, 5)):
                if read:
                    v = part.read()
                    assert c.mem_read() & 0xFF == v, (cls.__name__, k)
                    differs += v != good.read()
                else:
                    b = rng.getrandbits(8) if k else rng.randrange(16)
                    for m in (part.write, good.write, c.mem_write):
                        m(b)
            part.stop()
            good.stop()
            c.mem_end()
        assert bool(differs) == bool(fault)
