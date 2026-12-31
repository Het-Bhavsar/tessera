# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Protocol demos on real pins, checked from a logic-analyzer capture.

    python run.py --port /dev/ttyACM0 --la fx2lafw                # board + analyzer
    python run.py --port /dev/ttyACM0 --la fx2lafw --only uart_3M spi_mode0
    python run.py --port /dev/ttyACM0 --mhz 48                    # FPGA built with gen_interface.py --mhz 48
    python run.py --model                                         # chip model + emulated analyzer (CI)

Wiring (analyzer channel per chip pin) comes from wiring.json. Every run writes captures/<demo>.vcd
and capture_report.md; a passing hardware run is evidence at level FPGA (commit the report and
the captures with the date).
"""

import argparse
import datetime
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "sdk"))
sys.path.insert(0, HERE)

from demos import DEMOS  # noqa: E402
from la import ModelLA, SigrokLA, to_clock_grid  # noqa: E402
from tessera import Tessera  # noqa: E402
from tessera.regs import pincfg  # noqa: E402

CONFIG = ("pin", "side", "shift", "mask", "od", "lc", "lcdiv", "cpoly", "cinit", "ccfg", "cxor")


def reset(dev):
    """Stop every engine, drive its outputs low, zero its configuration and empty its FIFOs
    (between demos: a pin keeps its last level, and the next protocol may idle at the other one)."""
    for e in range(3):
        dev.load(e, " set x, 0\n mov pins, x\nend: jmp end")
        dev.configure(e, mask=0, od=0, pin=pincfg(out_base=0, out_count=24))
    dev.start(0b111)
    dev.wait(100)
    dev.stop(0b111)
    for e in range(3):
        dev.configure(e, **{k: 0 for k in CONFIG})
        while dev.status(e)["rx_count"]:
            dev.pop(e)


def span(trans, end, before=50e-6, after=1e-3):
    """The part of a capture worth decoding: 50 us before the first edge to 1 ms after the last,
    never past the end of the recording (the first entry of each signal is its level when the
    capture started, not an edge)."""
    edges = [t for tr in trans.values() for t, _ in tr[1:]]
    if not edges:
        return 0.0, end
    return max(0.0, min(edges) - before), min(end, max(edges) + after)


def pin_name(p):
    """Chip pin number (0-23) -> 'ui[n]' / 'uo[n]' / 'uio[n]'."""
    return f"ui[{p}]" if p < 8 else f"uo[{p - 8}]" if p < 16 else f"uio[{p - 16}]"


class Ctx:
    pass


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", help="Pico 2 bridge serial port")
    ap.add_argument("--model", action="store_true", help="run on the Python chip model")
    ap.add_argument("--la", default="fx2lafw", help="sigrok driver (fx2lafw, dreamsourcelab-dslogic, saleae-logic16, ...)")
    ap.add_argument("--la-conn", help="sigrok conn= string if more than one analyzer is attached")
    ap.add_argument("--rate", type=float, default=24e6, help="analyzer sample rate, Hz (default 24 MHz)")
    ap.add_argument("--la-settle", type=float, default=0.25,
                    help="seconds to let the analyzer arm before the protocol starts (default 0.25). "
                         "A streaming USB analyzer samples while it waits for its trigger and does "
                         "not stream for ever: do not make this longer than it has to be")
    ap.add_argument("--slack", type=float, default=0.25,
                    help="seconds of capture after the trigger on top of the demo's own length "
                         "(default 0.25), to cover the USB round trip of every host push. Shorten "
                         "it when the analyzer cannot stream that long at --rate")
    ap.add_argument("--retries", type=int, default=2,
                    help="retries when the analyzer recorded nothing at all (default 2). A capture "
                         "that decoded wrongly is never retried: that is a result, not a stall")
    ap.add_argument("--no-trigger", action="store_true",
                    help="record from the start instead of waiting for the first edge: at 16 MS/s and "
                         "above the wait itself can lose the capture (31 Dec 2026)")
    ap.add_argument("--mhz", type=float, default=60.0, help="chip clock the FPGA was built for")
    ap.add_argument("--wiring", default=os.path.join(HERE, "wiring.json"))
    ap.add_argument("--i2c-addr", type=lambda s: int(s, 0), default=0x50)
    ap.add_argument("--jumper-in", type=int, default=3, metavar="N",
                    help="the ui[N] the uo[1] jumper lands on (default 3 = header pin 29). Use 5, 6 "
                         "or 7 (pins 11, 12, 14) when pin 29 is taken, e.g. by the CP2102's TXD")
    ap.add_argument("--only", nargs="*", help="demo names to run")
    ap.add_argument("--out", default=os.path.join(HERE, "captures"))
    ap.add_argument("--report", default=os.path.join(HERE, "capture_report.md"))
    a = ap.parse_args()
    if not (a.model or a.port):
        ap.error("give --port (hardware) or --model")

    clock_hz = int(a.mhz * 1e6)
    wiring = json.load(open(a.wiring))["channels"]
    os.makedirs(a.out, exist_ok=True)
    rows = []
    for d in DEMOS:
        if a.only and d.name not in a.only:
            continue
        # Only hardware needs a channel: on the model the pins are recorded directly, so a clip
        # missing from the bench must not quietly drop a demo from the CI run.
        missing = [] if a.model else [n for n, p in d.signals.items() if pin_name(p) not in wiring]
        if missing:
            rows.append((d.name, None, f"skipped: no analyzer channel for {missing} in wiring.json"))
            continue
        ctx = Ctx()
        ctx.model, ctx.i2c_addr, ctx.rate, ctx.clock_hz = a.model, a.i2c_addr, a.rate, clock_hz
        ctx.jumper_in = a.jumper_in
        if a.model:
            from tessera.bench import Bench, attach_model
            dev = Tessera()
            dev.t.clock_hz = clock_hz
            ctx.bench = attach_model(Bench(), dev.model)
            la = ModelLA(dev, a.rate, seed=len(rows) + 1, clock_hz=clock_hz)
        else:
            dev = Tessera.serial(a.port, clock_hz=clock_hz, spi_hz=clock_hz // 8)
            reset(dev)
            la = SigrokLA(a.la, int(a.rate), a.la_conn, settle=a.la_settle)
        path = os.path.join(a.out, f"{d.name}.vcd")
        chans = {n: (p if a.model else wiring[pin_name(p)]) for n, p in d.signals.items()}
        for attempt in range(1, (1 if a.model else a.retries + 1) + 1):
            try:
                if not a.model and attempt > 1:
                    reset(dev)
                d.prepare(dev, ctx)
                first = next(iter(d.signals))           # trigger: first edge on the first signal
                # on hardware every push is a USB round trip, so a demo's bytes spread over
                # 10 ms, or over 50 ms when the PC is busy
                seconds = d.seconds if a.model else d.seconds + a.slack
                if a.no_trigger and not a.model:
                    seconds += a.la_settle              # the recording runs while arm() waits
                    la.arm(chans, seconds, path)
                else:
                    la.arm(chans, seconds, path, trigger=(chans[first] if not a.model else first, "e"))
                want = d.go(dev, ctx)
                dev.wait(int(seconds * clock_hz))
                trans, end = la.finish()
                start, stop = span(trans, end)
                sig = {n: to_clock_grid(trans.get(n, []), stop, clock_hz, start) for n in d.signals}
                ok, detail = d.check(sig, ctx, want)
            except Exception as e:                   # report and carry on with the next demo
                ok, detail = False, f"{type(e).__name__}: {e}"
            # Only a capture the analyzer failed to deliver is retried -- none at all, or one that
            # ends early because the analyzer stopped streaming. A complete capture that decoded
            # wrongly is a result, not a stall, and is reported as it stands.
            short = 0.0 if a.model else getattr(la, "short", 0.0)
            if ok:
                break
            if "the analyzer did not deliver the capture" not in detail and not short:
                break
            if short:
                detail += (f" -- and the analyzer stopped streaming after {short * 1e3:.0f} ms of the "
                           f"{seconds * 1e3:.0f} ms asked for, so the capture is cut short")
        if attempt > 1:
            detail += f" [{attempt} capture attempts]"
        rows.append((d.name, ok, detail))
        print(f"[{'PASS' if ok else 'FAIL' if ok is not None else 'SKIP'}] {d.name}: {detail}")
        dev.close() if not a.model else None

    where = "chip model + emulated analyzer" if a.model else f"Vaaman FPGA via {a.port}, sigrok {a.la}"
    with open(a.report, "w") as f:
        f.write(f"# Logic-analyzer protocol check, {datetime.date.today()}\n\n")
        f.write(f"Run: {where}; analyzer {a.rate / 1e6:g} MS/s; captures in `{a.out}`.\n")
        f.write("Decoded with the SDK's independent decoders and device models (tessera.decode, "
                f"tessera.devices) after putting each capture on the {a.mhz:g} MHz clock grid.\n\n")
        f.write("| Demo | Needs | Result | Detail |\n|---|---|---|---|\n")
        for name, ok, detail in rows:
            needs = next(d.needs for d in DEMOS if d.name == name) or "analyzer only"
            res = "PASS" if ok else "SKIP" if ok is None else "FAIL"
            f.write(f"| {name} | {needs} | {res} | {detail.replace('|', '/')} |\n")
    failed = [r for r in rows if r[1] is False]
    print(f"{len(rows) - len(failed)}/{len(rows)} passed or skipped; report: {a.report}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
