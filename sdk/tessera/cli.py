# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""tessera - command line.

    tessera asm uart/tx.tas -D BIT=521 --list     assemble (bundled program or a path)
    tessera programs                               list the bundled programs
    tessera info [--port /dev/ttyACM0]             ID, version, engines (simulator by default)
    tessera demo uart --text hello --vcd out.vcd   run a protocol on the simulated chip
"""

import argparse
import os
import sys

from . import asm
from .device import Tessera, TesseraError


def _programs():
    root = os.path.join(os.path.dirname(__file__), "programs")
    for d in sorted(os.listdir(root)):
        p = os.path.join(root, d)
        if os.path.isdir(p):
            for f in sorted(os.listdir(p)):
                if f.endswith(".tas"):
                    with open(os.path.join(p, f)) as fh:
                        first = fh.readline().lstrip("; ").strip()
                    yield f"{d}/{f}", first


def _device(port):
    if not port:
        return Tessera()
    try:
        return Tessera.serial(port)
    except ImportError:
        raise SystemExit("tessera: a serial port needs pyserial: pip install pyserial") from None
    except OSError as e:
        raise SystemExit(f"tessera: cannot open {port}: {e}") from None


def demo(args):
    from .decode import i2c_decode, spi_decode, uart_decode
    from .protocols import Crc, I2cHost, SpiHost, UartTx
    from .regs import CRC_PRESETS, ui, uio, uo
    from .sim import I2cTarget, Recorder, wire

    dev = Tessera()
    m = dev.model
    if args.protocol == "uart":
        rec = Recorder(m, {"tx": uo(1)})
        u = UartTx(dev, 0, uo(1), baud=args.baud)
        u.write(args.text.encode())
        dev.wait(11 * u.bit * (len(args.text) + 1))
        print("decoded from the TX pin:", bytes(uart_decode(rec["tx"], u.bit)[0]))
    elif args.protocol == "spi":
        rec = Recorder(m, {"mosi": uo(1), "sck": uo(2)})
        wire(m, uo(1), 4)
        spi = SpiHost(dev, 0, uo(1), uo(2), ui(4), mode=args.mode)
        back = spi.transfer(args.text.encode())
        print(f"mode {args.mode}: looped back {back!r}, MOSI decoded "
              f"{bytes(spi_decode(rec['mosi'], rec['sck'], args.mode >> 1, args.mode & 1))!r}")
    elif args.protocol == "i2c":
        rec = Recorder(m, {"sda": uio(0), "scl": uio(1)})
        tgt = I2cTarget(m, uio(0), uio(1), 0x50)
        acks = I2cHost(dev, 0, uio(0), uio(1), hz=args.hz).write(0x50, 0x5C)
        print(f"I2C {args.hz} Hz: ACKs {acks}, target got {[hex(b) for b in tgt.bytes]}, "
              f"bus decode {i2c_decode(rec['sda'], rec['scl'])}")
    elif args.protocol == "crc":
        for name, p in CRC_PRESETS.items():
            v = Crc(dev, 0, name).compute(b"123456789")
            print(f"{name:18s} {v:#010x}  {'ok' if v == p[6] else 'MISMATCH'}")
        return 0
    else:
        raise SystemExit(f"unknown demo {args.protocol}")
    if args.vcd:
        rec.write_vcd(args.vcd)
        print("waveform:", args.vcd)
    return 0


def main(argv=None):
    from . import __version__
    ap = argparse.ArgumentParser(prog="tessera", description="Tessera SDK")
    ap.add_argument("--version", action="version", version=f"tessera-sdk {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("asm", add_help=False)
    sub.add_parser("programs")
    p = sub.add_parser("info")
    p.add_argument("--port")
    p = sub.add_parser("demo")
    p.add_argument("protocol", choices=["uart", "spi", "i2c", "crc"])
    p.add_argument("--text", default="hello")
    p.add_argument("--baud", type=int, default=3_000_000)
    p.add_argument("--mode", type=int, default=0)
    p.add_argument("--hz", type=int, default=400_000)
    p.add_argument("--vcd")
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "asm":
        return asm.main(argv[1:])
    args = ap.parse_args(argv)
    if args.cmd == "programs":
        for name, first in _programs():
            print(f"{name:24s} {first}")
    elif args.cmd == "info":
        try:
            info = _device(args.port).info()
        except (TesseraError, IOError) as e:
            raise SystemExit(f"tessera: {e}") from None
        for k, v in info.items():
            print(f"{k:22s} {v}")
    elif args.cmd == "demo":
        return demo(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
