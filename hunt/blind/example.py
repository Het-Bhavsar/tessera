# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""An example of a secret device. Copy this file OUTSIDE the repository, change everything, tell nobody."""

SYNC = 0x4D             # first byte of every frame. The only thing the chip is told

CHIP = 37               # clocks per chip (one time slot), 24 to 100. At 60 MHz one clock is 16.7 ns

# The line code: what the wire does for a bit, one character per chip, 2 to 4 chips.
# (the bit before, this bit): levels. The two rows with the same bit before must differ.
CODE = {(0, 0): "1000", (0, 1): "1100",
        (1, 0): "1110", (1, 1): "1010"}


class Good:
    """The healthy device. `answer` gets a command of 1 to 3 bytes and returns 0 to 3 bytes."""

    def __init__(self):                 # state after a reset
        self.level = 0
        self.lamp = [0, 0, 0, 0]

    def answer(self, cmd):
        if cmd[:1] == b"L" and len(cmd) == 3:                   # set lamp n to brightness b
            self.lamp[cmd[1] & 3] = cmd[2]
            return b"."
        if cmd[:1] == b"Q" and len(cmd) == 2:                   # ask lamp n
            return bytes([self.lamp[cmd[1] & 3]])
        if cmd == b"0":                                         # all off
            self.lamp = [0, 0, 0, 0]
            return b"."
        return b"?"


class Bad(Good):
    """The same with one hidden bug: "all off" forgets lamp 3."""

    def answer(self, cmd):
        keep = self.lamp[3]
        out = super().answer(cmd)
        if cmd == b"0":
            self.lamp[3] = keep
        return out


# What a normal controller says on the wire while the chip listens. Every command should come up a few times,
# with different numbers in it: the chip can only attack with what it has heard.
TRAFFIC = [b"L\x00\x10", b"Q\x00", b"L\x03\xff", b"Q\x02", b"0", b"L\x01\x81", b"Q\x01", b"Q\x03", b"L\x02\x7e", b"0"]
