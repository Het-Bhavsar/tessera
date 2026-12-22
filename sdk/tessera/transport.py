# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""How the SDK reaches a chip. A transport only needs read(addr) and write(addr, value).

ModelTransport   the golden chip model in Python (no simulator, no hardware)
SerialTransport  a real chip through a USB-serial bridge (host/pico2-bridge firmware on a
                 Pico 2 next to the Vaaman FPGA or the chip)
"""

from .chip_model import ChipModel

# One SPI register frame: 8 command + 32 data bits at SCK = clk/16, plus framing
# (test/tessera_host.py drives exactly this): ~700 system clocks.
# One host SPI v2 frame at SCK = clk/8: CS_N setup 4 + 40 bits x 8 + hold 4 + CS_N high 16.
# (v1 needed SCK <= clk/16 and a STATUS read before every push or pop: ~1,400 clocks per word.)
SPI_ACCESS_CLOCKS = 344
# Quad host link (VERSION 5, HOSTCFG = 1): the same frame on 4 lanes, 10 SCK periods instead of 40.
QSPI_ACCESS_CLOCKS = 104


class Transport:
    clock_hz = 60_000_000

    def read(self, addr):
        raise NotImplementedError

    def write(self, addr, value):
        raise NotImplementedError

    def wait_clocks(self, n):
        """Let n chip clocks pass (simulation: run them; hardware: sleep)."""
        raise NotImplementedError

    # Optional (host SPI v2): frame(addr, value=None) -> (status byte, data). A transport with
    # it lets the SDK push or pop in one frame and read the FIFO flags from the same frame.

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

    def frame(self, addr, value=None):
        st = self.model.status_byte()                # captured when CS_N falls
        if value is None:
            return st, self.read(addr)
        self.write(addr, value)
        return st, 0

    def write(self, addr, value):
        self.model.write(addr, value)
        self.model.tick(self.access_clocks - 1)

    def set_quad(self, on):
        self.write(0x0C, int(bool(on)))              # HOSTCFG, sent in the old mode
        self.access_clocks = QSPI_ACCESS_CLOCKS if on else SPI_ACCESS_CLOCKS

    def wait_clocks(self, n):
        self.model.tick(int(n))


class SerialTransport(Transport):
    """Line protocol to the bridge firmware (one command per line, hex):
        V               ->  tessera-bridge 3.2
        Q 0|1           ->  K          (quad host link: writes HOSTCFG, then frames on 4 lanes)
        S hz            ->  hz         (SPI clock; the chip allows up to clk/8)
        W aa vvvvvvvv   ->  K
        R aa            ->  vvvvvvvv
        B aa n v1 v2 .. ->  K          (burst of writes to one address, e.g. IMEM_DATA)
        P e n v1 ..     ->  K          (push into engine e's TX FIFO; flow control on the bridge
                                        from the host SPI v2 status byte, one frame per try)
        D e n [tries]   ->  v1 .. vn   (pop from engine e's RX FIFO, same)
    Firmware: host/pico2-bridge (command handler tested in CI against a model of the SPI port).
    Evidence level: FPGA (Vaaman, 48 MHz build, 21 Dec 2026: fpga/vaaman/bringup/reports); no silicon."""

    def __init__(self, port, baud=115200, timeout=1.0, clock_hz=60_000_000, ser=None, spi_hz=None):
        if ser is None:
            import serial  # pyserial, optional dependency: pip install pyserial
            ser = serial.Serial(port, baud, timeout=timeout)
        self.ser = ser                       # anything with write(bytes) and readline()
        self.clock_hz = clock_hz
        if spi_hz:
            self.set_spi_hz(spi_hz)

    def set_quad(self, on):
        self._cmd(f"Q {int(bool(on))}")

    def set_spi_hz(self, hz):
        """Set the bridge's SCK; returns the rate it actually set."""
        return int(self._cmd(f"S {int(hz):x}"), 16)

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
        for i in range(0, len(values), 128):             # BRIDGE_MAX_WORDS in bridge.h
            chunk = values[i:i + 128]
            self._cmd(f"B {addr & 0x7F:02x} {len(chunk):x} " + " ".join(f"{v & 0xFFFFFFFF:08x}" for v in chunk))

    def push_words(self, eng, words):
        for i in range(0, len(words), 64):
            chunk = words[i:i + 64]
            self._cmd(f"P {eng:x} {len(chunk):x} " + " ".join(f"{w & 0xFFFFFFFF:08x}" for w in chunk))

    def drain_words(self, eng, n, tries=100000):
        out = []
        while len(out) < n:
            k = min(64, n - len(out))
            out += [int(v, 16) for v in self._cmd(f"D {eng:x} {k:x} {tries:x}").split()]
        return out

    def wait_clocks(self, n):
        import time
        time.sleep(n / self.clock_hz)

    def close(self):
        self.ser.close()
