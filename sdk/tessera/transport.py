# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""How the SDK reaches a chip. A transport only needs read(addr) and write(addr, value).

ModelTransport   the golden chip model in Python (no simulator, no hardware)
SerialTransport  a real chip through a USB-serial bridge (fpga/pico2/tessera_bridge.py on
                 the demo board's RP2040/RP2350, or the same firmware next to the Vaaman FPGA)
"""

from .chip_model import ChipModel

# One SPI register frame: 8 command + 32 data bits at SCK = clk/16, plus framing
# (test/tessera_host.py drives exactly this): ~700 system clocks.
SPI_ACCESS_CLOCKS = 700


class Transport:
    clock_hz = 60_000_000

    def read(self, addr):
        raise NotImplementedError

    def write(self, addr, value):
        raise NotImplementedError

    def wait_clocks(self, n):
        """Let n chip clocks pass (simulation: run them; hardware: sleep)."""
        raise NotImplementedError

    def close(self):
        pass


class ModelTransport(Transport):
    """Runs everything on tessera.chip_model.ChipModel. Each register access also lets
    `access_clocks` clocks pass, like a real SPI host would (set 1 for an ideal bus)."""

    def __init__(self, model=None, access_clocks=SPI_ACCESS_CLOCKS):
        self.model = model or ChipModel()
        self.access_clocks = max(1, access_clocks)

    def read(self, addr):
        v = self.model.read(addr)
        self.model.tick(self.access_clocks - 1)
        return v

    def write(self, addr, value):
        self.model.write(addr, value)
        self.model.tick(self.access_clocks - 1)

    def wait_clocks(self, n):
        self.model.tick(int(n))


class SerialTransport(Transport):
    """Line protocol to the bridge firmware (one command per line, hex):
        W aa vvvvvvvv   ->  K
        R aa            ->  vvvvvvvv
        B aa n v1 v2 .. ->  K          (burst of writes to one address, e.g. IMEM_DATA)
    Evidence level: written, not yet run on hardware (no silicon; FPGA bring-up pending)."""

    def __init__(self, port, baud=115200, timeout=1.0, clock_hz=60_000_000):
        import serial  # pyserial, optional dependency: pip install pyserial
        self.ser = serial.Serial(port, baud, timeout=timeout)
        self.clock_hz = clock_hz

    def _cmd(self, line):
        self.ser.write((line + "\n").encode())
        resp = self.ser.readline().decode().strip()
        if not resp or resp.startswith("E"):
            raise IOError(f"bridge: '{line}' -> '{resp or 'timeout'}'")
        return resp

    def read(self, addr):
        return int(self._cmd(f"R {addr & 0x7F:02x}"), 16)

    def write(self, addr, value):
        self._cmd(f"W {addr & 0x7F:02x} {value & 0xFFFFFFFF:08x}")

    def burst(self, addr, values):
        self._cmd(f"B {addr & 0x7F:02x} {len(values):x} " + " ".join(f"{v & 0xFFFFFFFF:08x}" for v in values))

    def wait_clocks(self, n):
        import time
        time.sleep(n / self.clock_hz)

    def close(self):
        self.ser.close()
