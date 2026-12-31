# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Vaaman bring-up: run this first on the board (Pico 2 bridge on USB, FPGA programmed).

    python smoke.py --port /dev/ttyACM0             # no wires besides the 5 SPI/reset wires
    python smoke.py --port /dev/ttyACM0 --jumper    # plus uo[1] -> ui[3] jumper
    python smoke.py --model                         # same script on the Python chip model (CI)
    python smoke.py --port /dev/ttyACM0 --mhz 48    # FPGA built with gen_interface.py --mhz 48

Writes bringup_report.md: every check with its result, so the run is evidence (level FPGA).
Checks, in order (each needs the previous one):
  1 link        bridge version, chip ID/VERSION/CAPS, status-byte marker on every frame
  2 spi sweep   2,000 random scratch write/read pairs at 1, 2, 4, 6 and 7.5 MHz SCK
  3 clock       the chip timebase against the PC clock over 2 s (expects --mhz, default 60, +-1 %)
  4 engines     every engine runs an echo program from block RAM (push -> pop)
  5 internal    UART at 3 Mbaud from uo[1] read back by another engine through the pin vector
                (the engines see the chip's own outputs), no wire needed
  6 jumper      (--jumper) UART at 1 and 3 Mbaud and Manchester through the real pads uo[1] -> ui[3]
"""

import argparse
import os
import random
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "sdk"))
from tessera import Tessera  # noqa: E402
from tessera.protocols import LineRx, LineTx, UartRx, UartTx  # noqa: E402
from tessera.regs import R_SCRATCH, ui, uo  # noqa: E402

results = []
CONFIG = ("pin", "side", "shift", "mask", "od", "lc", "lcdiv", "cpoly", "cinit", "ccfg", "cxor")


def clear(dev, *engines):
    """Stop engines, empty their RX FIFOs and zero their configuration before the next driver
    takes them over (a restart clears registers, not FIFOs)."""
    for e in engines:
        dev.stop(1 << e)
        dev.configure(e, **{k: 0 for k in CONFIG})
        while dev.status(e)["rx_count"]:
            dev.pop(e)


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    return ok


def link(dev):
    t = dev.t
    if hasattr(t, "_cmd"):
        check("bridge", t._cmd("V").startswith("tessera-bridge"), t._cmd("V"))
    info = dev.info()
    check("chip ID/VERSION/CAPS", info["version"] >= 3 and info["status_byte"] and info["engines"] == 3,
          str(info))
    if hasattr(t, "frame"):
        st, _ = t.frame(0x00)
        check("status byte marker", st & 3 == 1, f"{st:#010b}")


def spi_sweep(dev, n=2000):
    t = dev.t
    top = dev.clock_hz // 8                           # SCK <= clk/8 (7.5 MHz at 60, 6 at 48)
    rates = [r for r in (1_000_000, 2_000_000, 4_000_000, 6_000_000, 7_500_000) if r <= top] \
        if hasattr(t, "set_spi_hz") else [None]
    rng, best = random.Random(1), None
    for hz in rates:
        if hz:
            hz = t.set_spi_hz(hz)
        errors = 0
        for _ in range(n):
            v = rng.getrandbits(32)
            t.write(R_SCRATCH, v)
            errors += t.read(R_SCRATCH) != v
        label = f"{hz / 1e6:.2f} MHz" if hz else "model"
        check(f"spi {label}", errors == 0, f"{errors} errors in {n} write/read pairs")
        if errors == 0:
            best = hz
    if hasattr(t, "set_spi_hz") and best:
        t.set_spi_hz(best)
    return best


def clock(dev):
    if not hasattr(dev.t, "set_spi_hz"):
        return check("clock", True, "skipped on the model")
    t0, c0 = time.time(), dev.time()
    time.sleep(2)
    t1, c1 = time.time(), dev.time()
    mhz = ((c1 - c0) & 0xFFFFFFFF) / (t1 - t0) / 1e6
    want = dev.clock_hz / 1e6
    return check("clock", abs(mhz - want) < want / 100, f"{mhz:.3f} MHz (expected {want:g})")


def engines(dev):
    clear(dev, 0, 1, 2)          # the script before may have left a word in an RX FIFO
    for e in range(3):
        dev.load(e, "top: pull block\n mov isr, osr\n push block\n jmp top")
    dev.start(0b111)
    for e in range(3):
        dev.push(e, 0x5A00 + e)
        got = dev.drain(e, 1)
        check(f"engine {e} echo", got == [0x5A00 + e], str([hex(g) for g in got]))
    dev.stop(0b111)


def internal(dev):
    clear(dev, 0, 1, 2)
    tx = UartTx(dev, 0, uo(1), baud=3_000_000)
    rx = UartRx(dev, 1, uo(1), baud=3_000_000)      # reads the chip's own output pin
    msg = b"Tessera"
    got = b""
    for i in range(0, len(msg), 3):
        tx.write(msg[i:i + 3])
        got += rx.read(len(msg[i:i + 3]))
    check("internal UART 3 Mbaud", got == msg, repr(got))


def jumper(dev, inp=3):
    """inp: the ui[N] the uo[1] jumper lands on. 3 is header pin 29; 5, 6, 7 are pins 11, 12,
    14, for when pin 29 is taken (the CP2102's TXD wants it)."""
    pin = ui(inp)
    for baud in (1_000_000, 3_000_000):
        clear(dev, 0, 1)
        tx = UartTx(dev, 0, uo(1), baud=baud)
        rx = UartRx(dev, 1, pin, baud=baud)
        msg = bytes(range(0x41, 0x47))
        got = b""
        for i in range(0, len(msg), 3):
            tx.write(msg[i:i + 3])
            got += rx.read(3)
        check(f"jumper UART {baud // 1000} kbaud", got == msg, repr(got))
    clear(dev, 0, 1, 2)
    # Same frame and settings as sdk/tests/test_sdk.py::test_manchester_tx_to_rx_same_table.
    # Engine 2 transmits: it has never driven a pin in this run, so no output level left by the
    # UART programs reaches the line before the frame.
    from tessera.decode import to_words
    words = to_words([0x55, 0xD5, 0xDE, 0xAD, 0xBE, 0xEF, 0x01, 0x23])
    rx = LineRx(dev, 1, pin, code="manchester", chip_clocks=3, align=1)
    LineTx(dev, 2, uo(1), code="manchester", chip_clocks=3).send(words)
    got = rx.receive(2)
    check(f"jumper Manchester ({dev.clock_hz / 3e6:g} Mchip/s)", got == words, str([hex(g) for g in got]))


def report(path, title="Vaaman bring-up report"):
    with open(path, "w") as f:
        f.write(f"# {title}\n\n")
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}\n\n| Check | Result | Detail |\n|---|---|---|\n")
        for name, ok, detail in results:
            f.write(f"| {name} | {'PASS' if ok else 'FAIL'} | {detail} |\n")
    print("wrote", path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port")
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--jumper", action="store_true")
    ap.add_argument("--jumper-in", type=int, default=3, metavar="N",
                    help="the ui[N] the uo[1] jumper lands on (default 3 = header pin 29)")
    ap.add_argument("--report", default="bringup_report.md")
    ap.add_argument("--mhz", type=float, default=60.0, help="chip clock the FPGA was built for")
    a = ap.parse_args()
    dev = Tessera() if a.model or not a.port else Tessera.serial(
        a.port, clock_hz=int(a.mhz * 1e6), spi_hz=1_000_000)   # safe at any clock; the sweep raises it
    if a.model and a.jumper:                       # the jumper, on the model's board
        from tessera.bench import Bench, attach_model
        attach_model(Bench(), dev.model).net("jumper", [uo(1), ui(a.jumper_in)], push_pull=True)
    link(dev)
    spi_sweep(dev, 200 if a.model else 2000)
    clock(dev)
    engines(dev)
    internal(dev)
    if a.jumper:
        jumper(dev, a.jumper_in)
    report(a.report)
    sys.exit(0 if all(ok for _, ok, _ in results) else 1)


if __name__ == "__main__":
    main()
