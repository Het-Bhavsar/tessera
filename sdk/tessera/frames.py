# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Compile a packet into a program.

The host link (SPI, ~1400 clocks per word) is far slower than USB or 10BASE-T, so a packet is
sent from program memory: the SDK turns the packet's fields into instructions that load them
32 bits at a time and hand them to the CRC unit and the line coder. The chip still does all
the wire work: line coding, bit stuffing, the CRC, and the timing of every bit.

    p = FrameProgram(msb_first=False)
    p.line(bits)              # bits to the wire only
    p.line(bits, crc=True)    # bits to the CRC unit and the wire
    p.text()                  # the .tas source
"""


class FrameProgram:
    def __init__(self, msb_first=False):
        self.msb_first = msb_first
        self.lines = []
        self.started = False

    def emit(self, line):
        self.lines.append("        " + line)

    def label(self, name):
        self.lines.append(f"{name}:")

    def _word(self, chunk):
        n = len(chunk)
        if self.msb_first:
            return sum(b << (31 - i) for i, b in enumerate(chunk)), n
        return sum(b << i for i, b in enumerate(chunk)), n

    def line(self, bits, crc=False, start_after_first=False):
        """Queue bits for the wire (and the CRC unit). With start_after_first, the line coder
        is switched on right after the first chunk is queued, so the line starts with no gap."""
        bits = list(bits)
        for k in range(0, len(bits), 32):
            v, n = self._word(bits[k:k + 32])
            self.emit(f"set x, {v & 0xFFFF}")
            self.emit(f"set xhi, {v >> 16}")
            self.emit("mov osr, x")
            if crc:
                self.emit(f"out crc, {n}")
                self.emit("mov osr, x")
            self.emit(f"out line, {n}")
            if start_after_first and k == 0:
                self.emit("lc on")

    def text(self, header=""):
        return header + "\n".join(self.lines) + "\n"
