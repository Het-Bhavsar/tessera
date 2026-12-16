"""Tessera golden model (stub).

The model is the specification: cocotb tests run it in lockstep with the RTL.
Week 1 covers the register map that exists in RTL today. Engines are added when ISA v0 is frozen.
"""

ID_VALUE = 0x54455331
VERSION_VALUE = 0x00000002
MASK32 = 0xFFFFFFFF


class TesseraModel:
    def __init__(self):
        self.reset()

    def reset(self):
        self.now = 0
        self.scratch = 0
        self.gpio_out = 0
        self.gpio_oe = 0
        self.gpio_in = 0

    def tick(self, cycles=1):
        self.now = (self.now + cycles) & MASK32

    def read(self, addr):
        regs = {
            0x00: ID_VALUE,
            0x01: VERSION_VALUE,
            0x02: self.now,
            0x03: self.scratch,
            0x04: self.gpio_out,
            0x05: self.gpio_oe,
            0x06: self.gpio_in,
            0x0B: (4 << 8) | 4,   # CAPS: 16-word flop build, 4 engines
        }
        return regs.get(addr & 0x7F, 0)

    def write(self, addr, value):
        addr &= 0x7F
        if addr == 0x03:
            self.scratch = value & MASK32
        elif addr == 0x04:
            self.gpio_out = value & 0xFFFFFF
        elif addr == 0x05:
            self.gpio_oe = value & 0xFFFFFF


class Engine:
    """Placeholder for one engine. ISA v0 is frozen (docs/isa.md); cycle model is the next task."""

    def __init__(self, program=None):
        self.program = list(program or [])
        self.pc = 0
        self.x = self.y = 0
        self.isr = self.osr = 0

    def step(self):
        raise NotImplementedError("engine cycle model not written yet")


if __name__ == "__main__":
    m = TesseraModel()
    assert m.read(0x00) == ID_VALUE
    m.write(0x03, 0xDEADBEEF)
    assert m.read(0x03) == 0xDEADBEEF
    m.tick(10)
    assert m.read(0x02) == 10
    print("model self-check ok")
