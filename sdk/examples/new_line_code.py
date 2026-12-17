"""A line coding the chip was never designed for, added in software: a 16-bit table.

Inverted Manchester (G. E. Thomas convention: 1 = high-to-low, 0 = low-to-high) is not one of
the built-in codes. We write its table, send a frame through the transmitter and decode it with
the receiver using the same table: no RTL change.

Like any Manchester link, a frame starts with a preamble so the receiver can find bit phase.
`align` says on which chip of the first bit the first edge from idle falls: with idle low and a
leading 1 (chips 1,0), the edge is on chip 0, so align = 0 (standard Manchester uses align = 1)."""
from tessera import Tessera
from tessera.decode import to_words
from tessera.protocols import LineRx, LineTx
from tessera.regs import line_table, ui, uo
from tessera.sim import wire

THOMAS = (line_table({(p, b): ([1, 0] if b else [0, 1]) for p in (0, 1) for b in (0, 1)}), 2, 0)

dev = Tessera()
wire(dev.model, uo(3), 4)                       # TX pin -> RX pin
# 16 clocks per chip (1.9 Mbit/s): the host refills the FIFO over SPI fast enough (see LineTx)
rx = LineRx(dev, 1, ui(4), code=THOMAS, chip_clocks=16, align=0, eof_n=2)
frame = b"\x55\x55\xd5\x12" + b"new code"     # preamble + start delimiter + payload
LineTx(dev, 0, uo(3), code=THOMAS, chip_clocks=16).send(to_words(frame))
got = b"".join(w.to_bytes(4, "little") for w in rx.receive(3))
print(got)
assert got == frame
