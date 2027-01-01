# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Protocol demos for the logic analyzer. Each demo starts a protocol on the chip with known
data, the analyzer records the pins, and the check decodes the capture with the SDK's
independent decoders and device models (written from each protocol's specification, never
from Tessera's tables or programs).

A demo is: the pins it records, how long, `prepare(dev, ctx)` (load and configure the engines
before the analyzer arms, so every pin already sits at its idle level and the analyzer can
trigger on the first real edge), `go(dev, ctx)` (start the protocol, return what the
wire should carry) and `check(sig, ctx, want)` (sig: {name: samples on the chip's clock
grid}; returns (ok, detail)). `ctx.clock_hz` is the chip clock. `ctx.model` is True on the Python chip model, where the slow
protocols run at 1/20 time scale to keep CI short; on hardware everything runs at full scale.
"""

from tessera.decode import i2c_decode, spi_decode, uart_decode, usb_decode
from tessera.devices import DmxReceiver, IrReceiver, Ws2812Chain
from tessera.protocols import DmxTx, I2cBus, LineTx, NecTx, SpiHost, UartTx, UsbTx, Ws2812
from tessera.regs import line_table, pincfg, shiftcfg, ui, uio, uo

DEMOS = []


def demo(name, signals, seconds, needs=""):
    def wrap(cls):
        cls.name, cls.signals, cls.seconds, cls.needs = name, signals, seconds, needs
        DEMOS.append(cls())
        return cls
    return wrap


def replay(device, net, samples):
    """Feed captured samples through a device model, one per chip clock."""
    for now, v in enumerate(samples):
        device.clock({net: v}, now)
    return device


def chips(samples, chip_clocks, start=None):
    """Turn a captured line back into chips: each run of one level is round(len / chip) chips.
    Tolerates the analyzer's sampling jitter. Starts at the first edge unless start is given."""
    i = start if start is not None else next((k for k in range(1, len(samples))
                                              if samples[k] != samples[k - 1]), len(samples))
    out, n = [], 1
    for k in range(i + 1, len(samples)):
        if samples[k] == samples[k - 1]:
            n += 1
        else:
            out += [samples[k - 1]] * round(n / chip_clocks)
            n = 1
    return out


def deskew(a, b, max_clocks):
    """A differential pair as the analyzer saw it: the two lines may switch one sample apart.
    Levels that are equal for at most max_clocks are such a skew, not a state: hold the last one."""
    a, b, i = list(a), list(b), 1
    while i < len(a):
        j = i
        while j < len(a) and a[j] == b[j]:
            j += 1
        if 0 < j - i <= max_clocks:
            a[i:j], b[i:j] = [a[i - 1]] * (j - i), [b[i - 1]] * (j - i)
        i = max(j, i + 1)
    return a, b


def bit_timing(samples, bit_clocks, starts, frame_bits=10):
    """Inside each frame (start edge to the end of its stop bit), how far every edge sits from
    the start edge's bit grid, in bits: (worst deviation, edges checked). Gaps between frames
    are not on a grid (they depend on when the host refills the FIFO), so they are skipped."""
    edges = [k for k in range(1, len(samples)) if samples[k] != samples[k - 1]]
    dev = [abs((e - s) / bit_clocks - round((e - s) / bit_clocks))
           for s in starts for e in edges if s < e < s + frame_bits * bit_clocks]
    return (max(dev) if dev else 0.0), len(dev)


@demo("uart_3M", {"tx": uo(1)}, 0.002)
class Uart3M:
    data = b"Tessera on FPGA\x00\xff\x55\xaa"

    def prepare(self, dev, ctx):
        self.u = UartTx(dev, 0, uo(1), baud=3_000_000)

    def go(self, dev, ctx):
        self.u.write(self.data)
        return self.data

    def check(self, sig, ctx, want):
        out, starts = uart_decode(sig["tx"], self.u.bit)
        got = bytes(out)
        jit, n = bit_timing(sig["tx"], self.u.bit, starts)
        return got == want, (f"decoded {got!r}; {n} edges inside frames, worst {jit:.2f} bit off the "
                             f"bit grid (analyzer resolution {1 / ctx.rate * 3e6:.2f} bit)")


@demo("uart_115200", {"tx": uo(1)}, 0.004)
class Uart115200:
    data = b"Hello, Jane Street"

    def prepare(self, dev, ctx):
        self.u = UartTx(dev, 0, uo(1), baud=115_200)

    def go(self, dev, ctx):
        self.u.write(self.data)
        return self.data

    def check(self, sig, ctx, want):
        got = bytes(uart_decode(sig["tx"], self.u.bit)[0])
        return got == want, f"decoded {got!r} (bit = {self.u.bit} clocks)"


def _spi(mode):
    @demo(f"spi_mode{mode}", {"mosi": uo(2), "sck": uo(3)}, 0.001)
    class Spi:
        data = bytes([0x9F, 0x00, 0xA5, 0x3C])

        def prepare(self, dev, ctx):
            self.spi = SpiHost(dev, 1, mosi=uo(2), sck=uo(3), miso=ui(4), hz=3_750_000, mode=mode)

        def go(self, dev, ctx):
            self.spi.transfer(self.data)
            return self.data

        def check(self, sig, ctx, want):
            got = bytes(spi_decode(sig["mosi"], sig["sck"], cpol=mode >> 1, cpha=mode & 1))
            return got == want, f"MOSI decoded {got.hex()} (mode {mode}, {ctx.clock_hz / self.spi.half / 2e6:g} MHz SCK)"


for _m in range(4):
    _spi(_m)


@demo("i2c_400k", {"sda": uio(0), "scl": uio(1)}, 0.002,
      needs="4.7 kOhm pull-ups to 3.3 V on uio[0] SDA and uio[1] SCL; a target at --i2c-addr "
            "(e.g. a 24C02 EEPROM at 0x50) to see ACKs")
class I2c400k:
    def prepare(self, dev, ctx):
        if ctx.model:
            from tessera.devices import I2cDevice
            ctx.bench.net("sda", uio(0))
            ctx.bench.net("scl", uio(1))
            ctx.bench.add(I2cDevice("sda", "scl", ctx.i2c_addr))
        self.bus = I2cBus(dev, 2, uio(0), uio(1), hz=400_000)

    def go(self, dev, ctx):
        self.acks = self.bus.write(ctx.i2c_addr, b"\x00\x42")
        return ctx.i2c_addr

    def check(self, sig, ctx, want):
        segs = i2c_decode(sig["sda"], sig["scl"])
        if not segs or not segs[0]:
            return False, "no START/address seen (pull-ups fitted?)"
        addr, ack = segs[0][0]
        ok = addr == want << 1 and [a for _, a in segs[0]] == list(self.acks[:len(segs[0])])
        return ok, (f"address byte {addr:#04x}, ACKs on the wire {[a for _, a in segs[0]]}, "
                    f"engine saw {self.acks}")


@demo("ws2812", {"din": uo(1)}, 0.002, needs="optional: a WS2812 strip on uo[1] (5 V strips "
      "usually read 3.3 V data; keep the wire short)")
class Ws2812Demo:
    colors = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (16, 32, 64)]

    def prepare(self, dev, ctx):
        self.w = Ws2812(dev, 0, uo(1))

    def go(self, dev, ctx):
        self.w.show(self.colors)
        return self.colors

    def check(self, sig, ctx, want):
        leds = replay(Ws2812Chain("din", len(want), clock_hz=ctx.clock_hz), "din", sig["din"])
        ok = bool(leds.frames) and leds.frames[0] == want and not leds.errors
        return ok, f"LED model latched {leds.frames[:1]}, timing errors {leds.errors[:3]}"


@demo("dmx512", {"dmx": uo(1)}, 0.004, needs="optional: an RS-485 transceiver and a DMX fixture")
class Dmx:
    slots = bytes([255, 0, 128, 64, 1])

    def prepare(self, dev, ctx):
        """Start the transmitter before the capture: the line must idle high (MARK) before the
        first BREAK, as on a real DMX link; a pin that sits low from reset would read as a BREAK."""
        self.tx = DmxTx(dev, 0, uo(1))
        dev.wait(2000)

    def go(self, dev, ctx):
        self.tx.send(self.slots, start_code=0)
        return (0, self.slots)

    def check(self, sig, ctx, want):
        rx = replay(DmxReceiver("dmx", clock_hz=ctx.clock_hz), "dmx", sig["dmx"])
        got = [(p[0], bytes(p[1])) for p in rx.packets if p[0] is not None]
        return got[:1] == [want] and not rx.errors, f"receiver model: {got[:1]}, errors {rx.errors[:3]}"


@demo("nec_ir", {"led": uo(1)}, 0.090, needs="optional: an IR LED (with transistor) on uo[1]")
class Nec:
    def prepare(self, dev, ctx):
        self.scale = 20 if ctx.model else 1
        self.tx = NecTx(dev, 0, uo(1), time_scale=self.scale)

    def go(self, dev, ctx):
        self.tx.send(0x01, 0xFE)
        return (0x01, 0xFE, True)

    def check(self, sig, ctx, want):
        ir = replay(IrReceiver("led", clock_hz=ctx.clock_hz, time_scale=self.scale), "led", sig["led"])
        f = ir.carrier_hz()
        lo, hi = (min(f), max(f)) if f else (0, 0)
        carrier = f"{lo / 1e3:.2f}-{hi / 1e3:.2f} kHz" if f else "none"   # nominal (unscaled) units
        ok = ir.codes[:1] == [want] and not ir.errors and bool(f) and all(36_000 <= x <= 40_000 for x in f)
        return ok, f"IR receiver model: {ir.codes[:1]}, carrier {carrier}, errors {ir.errors[:3]}"


@demo("usb_low_speed", {"a": uo(4), "b": uo(5)}, 0.001,
      needs="logic level only: no USB transceiver; D+ on uo[5], D- on uo[4] at low speed")
class UsbLs:
    def prepare(self, dev, ctx):
        self.u = UsbTx(dev, 0, uo(4), "low")

    def go(self, dev, ctx):
        self.u.token("SETUP", 0x00, 0x0)
        self.u.data(bytes([0x80, 0x06, 0x00, 0x01, 0x00, 0x00, 0x40, 0x00]), pid=0x3)
        return [("SETUP", True), ("DATA0", True)]

    def check(self, sig, ctx, want):
        dm, dp = deskew(sig["a"], sig["b"], int(ctx.clock_hz / ctx.rate) + 1)   # SE0 is 2 bits
        pk = usb_decode(dp, dm, self.u.bit, low_speed=True)
        got = [(p["name"], p["crc_ok"]) for p in pk]
        return got == want, f"packets {got}, EOP bits {[p['eop_bits'] for p in pk]}"


THOMAS = (line_table({(p, b): ([1, 0] if b else [0, 1]) for p in (0, 1) for b in (0, 1)}), 2, 0)


@demo("new_line_coding", {"line": uo(3)}, 0.001)
class Thomas:
    """Inverted Manchester (G. E. Thomas: 1 = high-to-low), a coding the chip was not built
    for, defined here as a 16-bit table."""
    words = [0xDEADBEEF, 0x0F0F5A5A]
    chip = 6

    def prepare(self, dev, ctx):
        self.tx = LineTx(dev, 0, uo(3), code=THOMAS, chip_clocks=self.chip)

    def go(self, dev, ctx):
        self.tx.send(self.words)
        bits = [(w >> k) & 1 for w in self.words for k in range(32)]
        return [c for b in bits for c in ([1, 0] if b else [0, 1])]

    def check(self, sig, ctx, want):
        got = chips(sig["line"], self.chip)
        idx = next((k for k in range(len(got) - len(want) + 1) if got[k:k + len(want)] == want), -1)
        if idx < 0:      # the first chip may start on the idle level (no edge to find it by)
            idx = next((k for k in range(len(got) - len(want) + 2)
                        if [want[0]] + got[k:k + len(want) - 1] == want), -1)
        return idx >= 0, f"{len(want)} chips expected, found at chip {idx} of {len(got)}"


@demo("three_at_once", {"tx": uo(1), "mosi": uo(2), "sck": uo(3), "din": uo(6)}, 0.002)
class Three:
    def prepare(self, dev, ctx):
        self.u = UartTx(dev, 0, uo(1), baud=1_000_000)
        self.spi = SpiHost(dev, 1, mosi=uo(2), sck=uo(3), miso=ui(4), hz=3_750_000)
        self.w = Ws2812(dev, 2, uo(6))

    def go(self, dev, ctx):
        self.u.write(b"UART")
        self.spi.transfer(b"\x5a\xc3")
        self.w.show([(1, 2, 3), (4, 5, 6)])
        return (b"UART", b"\x5a\xc3", [(1, 2, 3), (4, 5, 6)])

    def check(self, sig, ctx, want):
        u = bytes(uart_decode(sig["tx"], self.u.bit)[0])
        s = bytes(spi_decode(sig["mosi"], sig["sck"]))
        leds = replay(Ws2812Chain("din", 2, clock_hz=ctx.clock_hz), "din", sig["din"])
        led = leds.frames[0] if leds.frames else None
        return (u, s, led) == want, f"UART {u!r}, SPI {s.hex()}, LEDs {led}"


# Engine 0: a UART transmitter that needs no host: 8N1 bytes counting 0, 1, 2, ..., one every
# 20 bit times (10 of frame, 10 of idle) on the absolute-time grid.
COUNTER_UART = """
        set x, 0
        set pins, 1
        set t, 1000             ; idle high before the first start bit
byte:   mov osr, x
        set y, 7
        waitt BIT
        set pins, 0             ; start bit
bit:    waitt BIT
        out pins, 1
        jmp y--, bit
        waitt BIT * 11          ; stop bit and 10 idle bits
        set pins, 1
        add x, 1
        jmp byte
"""

# Engine 2: a WS2812 LED that needs no host: its 24-bit colour counts 0, 1, 2, ..., one frame
# every PERIOD clocks (30 us of data, then low for longer than the 50 us latch time).
COUNTER_LED = """
        set x, 0
        set t, 1000
frame:  mov osr, x
        out line, 24            ; coder still off: fills its buffer
        waitt PERIOD
        lc on
        wait 1 lcidle
        lc off
        add x, 256              ; the colour is in bits 31:8
        jmp frame
"""


@demo("live_reprogram", {"uart": uo(1), "load": uo(2), "a": uo(4), "b": uo(5), "led": uo(6)}, 0.001)
class LiveReprogram:
    """Engine 1 is given four protocols in a row on the same two pins, with no chip reset, while
    engines 0 and 2 keep transmitting. Those two run without the host, so a pause of any length
    would show as a missing count or a stretched interval. uo[2] is high while engine 1 is being
    reprogrammed (a host GPIO), which splits the capture into the four protocols."""
    uart_bytes, spi0, spi3 = b"\x5a\xe1", b"\x96\x0f", b"\xa5\x3c"
    chip = 12               # 6 analyzer samples at 48 MHz; 3 are too few to count chips reliably

    def prepare(self, dev, ctx):
        self.bit, self.period = dev.clocks(500_000), dev.clocks(10_000)
        dev.gpio(out=0)
        dev.load(0, COUNTER_UART, BIT=self.bit)
        dev.configure(0, pin=pincfg(out_base=uo(1), out_count=1, set_base=uo(1), set_count=1),
                      shift=shiftcfg(out_right=1), mask=1 << uo(1))
        dev.load(2, COUNTER_LED, PERIOD=self.period)
        dev.configure(2, **Ws2812.regs(uo(6), round(ctx.clock_hz * 400e-9)))

    def go(self, dev, ctx):
        def reprogram(driver, *args, **kw):
            dev.gpio(out=1 << uo(2))
            d = driver(dev, 1, *args, **kw)
            dev.gpio(out=0)
            return d

        dev.start(0b101)
        reprogram(SpiHost, mosi=uo(4), sck=uo(5), miso=ui(4)).transfer(self.spi0)
        u = reprogram(UartTx, uo(4), baud=1_000_000)
        self.bit1 = u.bit
        u.write(self.uart_bytes)
        dev.wait(30 * u.bit)
        reprogram(LineTx, uo(4), code=THOMAS, chip_clocks=self.chip).send([0xDEADBEEF])
        dev.wait(80 * self.chip)
        reprogram(SpiHost, mosi=uo(4), sck=uo(5), miso=ui(4), mode=3).transfer(self.spi3)

    def check(self, sig, ctx, want):
        # engine 1: the four stretches where the marker is low after a reload
        load = sig["load"]
        edges = [k for k in range(1, len(load)) if load[k] != load[k - 1]]
        if len(edges) != 8:
            return False, f"{len(edges) // 2} of 4 reloads in the capture"
        ups, downs = edges[::2], edges[1::2]
        runs = [(sig["a"][s:e], sig["b"][s:e]) for s, e in zip(downs, ups[1:] + [len(load)])]
        line = [c for k in range(32) for c in ([1, 0] if 0xDEADBEEF >> k & 1 else [0, 1])]
        got = chips(runs[2][0], self.chip)
        if got[:63] != line[:63]:               # the first chip is at the idle level: no edge to see
            got = [line[0]] + got
        ok1 = [bytes(spi_decode(*runs[0])) == self.spi0,
               bytes(uart_decode(runs[1][0], self.bit1)[0]) == self.uart_bytes,
               got[:63] == line[:63],                  # the last chip runs into the idle level
               bytes(spi_decode(*runs[3], cpol=1, cpha=1)) == self.spi3]

        # engines 0 and 2: every count present, evenly spaced to one analyzer sample per edge
        slack = 2 * (ctx.clock_hz / ctx.rate) + 1
        data, starts = uart_decode(sig["uart"], self.bit)
        off0 = max((abs(b - a - 20 * self.bit) for a, b in zip(starts, starts[1:])), default=1e9)
        ok0 = data == [k & 0xFF for k in range(len(data))] and off0 <= slack
        leds = replay(Ws2812Chain("led", 1, clock_hz=ctx.clock_hz), "led", sig["led"])
        counts = [g << 16 | r << 8 | b for ((r, g, b),) in leds.frames]
        rises = [k for k in range(1, len(sig["led"])) if sig["led"][k] > sig["led"][k - 1]]
        firsts = rises[::24]
        off2 = max((abs(b - a - self.period) for a, b in zip(firsts, firsts[1:])), default=1e9)
        ok2 = counts == list(range(len(counts))) and not leds.errors and off2 <= slack
        covered = bool(starts and firsts) and max(starts[0], firsts[0]) < ups[0] + 20 * self.period \
            and min(starts[-1], firsts[-1]) > downs[-1]
        ms = "/".join(f"{(d - u) / ctx.clock_hz * 1e3:.2f}" for u, d in zip(ups, downs))
        return all(ok1) and ok0 and ok2 and covered, (
            f"engine 1 SPI mode 0, UART, new line coding, SPI mode 3: {ok1}, reloads {ms} ms; meanwhile "
            f"engine 0 sent {len(data)} UART bytes (in order {ok0}, spacing within {off0:.0f} clocks), "
            f"engine 2 {len(counts)} LED frames (in order {ok2}, spacing within {off2:.0f} clocks)")


# The demos added on 22 Dec 2026 (atlas line codes, newer protocols, the identifier) live in
# demos_more.py and register themselves in DEMOS when it is imported.
import demos_more  # noqa: E402,F401
import demos_wires  # noqa: E402,F401  (1 Jan 2027: what the chip sends with no device on the wires)
