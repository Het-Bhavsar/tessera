# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""CAN over real parts: two SN65HVD230 transceivers joined by a CANH / CANL pair.

    python can.py --port /dev/ttyACM0 --mhz 48 --la fx2lafw
    python can.py --model                                   # chip model + a model of the two transceivers

Wires (Vaaman outer header, in the order of the module's own pins 3.3V, GND, CAN RX, CAN TX):
  module A - pins 40, 38, 36 (uio[5]), 34 (uio[7])
  module B - pins 39, 37, 35 (uio[1]), 33 (uio[2])
  CANH - CANH and CANL - CANL between the modules; analyzer channel D6 on CANL (for --la)

Checks at each bit rate, then writes can_report.md:
  no receiver   a frame nobody acknowledges must be reported as not acknowledged
  A to B        engine 1 sends through module A, engine 0 receives and acknowledges through module B,
                so the frame and its ACK both cross the pair
  B to A        the same with the pins swapped
  arbitration   engine 1 on module A and engine 2 on module B start two frames on the same clock:
                the lower identifier wins, the other stops, waits and sends again. Engine 0
                acknowledges through module A or B in turn
  no-ACK arb.   above --arb-max: the same race with every pin push-pull and nobody acknowledging.
                Not decoded on CANL: the sender counts 11 recessive bits before it sends again, and
                without an ACK that is 2 bits short of the standard gap. A standard node would send
                an error frame here; the CAN programs have none
With --la the independent decoder (tessera.decode) reads CANL itself and must find the same frames.

Every pin is push-pull except the one engine 0 shares with a sender in the arbitration check: that
one is open drain and rises on the FPGA's weak pull-up only: 1.0-1.1 us measured on the Vaaman on
21 Dec 2026, too slow for 500 kbit/s (the model fails there too). A pull-up resistor would lift that.
All three engines share the chip's clock, so clock tolerance between nodes is not tested here.
"""

import argparse
import os
import random
import sys
from collections import deque

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", d) for d in ("bringup", "capture")]

import smoke  # noqa: E402  (also puts the SDK on the path)
from la import ModelLA, SigrokLA, to_clock_grid  # noqa: E402
from smoke import check, clear  # noqa: E402
from tessera import Tessera  # noqa: E402
from tessera.bench import Bench, Device, attach_model  # noqa: E402
from tessera.decode import can_decode  # noqa: E402
from tessera.protocols import CanRx, CanTx  # noqa: E402
from tessera.regs import uio  # noqa: E402

A, B = (uio(7), uio(5)), (uio(2), uio(1))       # (CAN TX, CAN RX) pins of each module
CANL = "D6"
CORNERS = [(0x000, b""), (0x7FF, b""), (0x000, bytes(8)), (0x7FF, b"\xff" * 8), (0x555, b"\xaa" * 4)]


class Transceivers(Device):
    """Two SN65HVD230 on one pair, on the chip model. A module drives the pair dominant while its
    CAN TX is 0; both report the pair on CAN RX, `loop` clocks later in all."""

    def __init__(self, loop):
        super().__init__()
        self.pair = deque([1] * loop)
        self.drive = {"rx_a": 1, "rx_b": 1}

    def clock(self, lv, now):
        self.pair.append(lv["tx_a"] & lv["tx_b"])
        self.drive["rx_a"] = self.drive["rx_b"] = self.pair.popleft()


def random_frame(rng):
    return rng.getrandbits(11), rng.randbytes(rng.randint(0, 8))


def load_sender(dev, eng, module, frame, bit, od=False):
    tx, rx = module
    dev.load(eng, CanTx.program_text(*frame, bit))
    dev.configure(eng, **{**CanTx.regs(tx, rx, bit), "od": od << tx})


def load_receiver(dev, module, bit, od=False):
    tx, rx = module
    dev.load(0, CanRx.program, BIT=bit, L=CanRx.L)
    dev.configure(0, **{**CanRx.regs(rx, tx, bit), "od": od << tx})


def result(dev, eng, n):
    return dev.drain(eng, n, tries=500 if dev.model else 60000)


def received(dev, frames):
    """The words engine 0 pushed for these frames, unpacked."""
    out = []
    for _, data in frames:
        out.append(CanRx.unpack(result(dev, 0, CanRx.words_for(len(data)))))
    return out


def one_way(dev, src, dst, bit, frames, log):
    frame = (0x2A5, b"\x12\x34")
    load_sender(dev, 1, src, frame, bit)
    dev.start(0b010, flush_mask=0b010)
    unheard = result(dev, 1, 1)
    log.append((*frame, False))
    load_receiver(dev, dst, bit)
    dev.stop(0b010)
    dev.start(0b001, flush_mask=0b001)
    acked = good = 0
    for frame in frames:
        dev.stop(0b010)
        load_sender(dev, 1, src, frame, bit)
        dev.start(0b011, restart_mask=0b010, flush_mask=0b010)
        acked += result(dev, 1, 1) == [0]
        good += received(dev, [frame]) == [(*frame, True)]
        log.append((*frame, True))
    n = len(frames)
    return unheard == [1] and acked == good == n, \
        f"{good} of {n} frames received intact, {acked} acknowledged; without a receiver: " \
        + ("not acknowledged, as it must be" if unheard == [1] else f"wrong result {unheard}")


def arbitration(dev, bit, pairs, log):
    wins, good = {1: 0, 2: 0}, 0
    for ack_on, half in ((B, pairs[::2]), (A, pairs[1::2])):
        dev.stop(0b111)
        load_receiver(dev, ack_on, bit, od=True)
        dev.start(0b001, flush_mask=0b001)
        for f1, f2 in half:
            dev.stop(0b110)
            load_sender(dev, 1, A, f1, bit, od=ack_on is A)
            load_sender(dev, 2, B, f2, bit, od=ack_on is B)
            dev.start(0b111, restart_mask=0b110, flush_mask=0b110)
            win, lose = (1, 2) if f1[0] < f2[0] else (2, 1)
            order = sorted((f1, f2))
            ok = result(dev, win, 1) == [0] and result(dev, lose, 2) == [2, 0]
            good += ok and received(dev, order) == [(*f, True) for f in order]
            wins[win] += 1
            log += [(*f, True) for f in order]
    return good == len(pairs), f"{good} of {len(pairs)} rounds: lower identifier first, the other " \
        f"sent again, both received and acknowledged (module A had the lower one {wins[1]} times, B {wins[2]})"


def arbitration_no_ack(dev, bit, pairs, log):
    good = 0
    for f1, f2 in pairs:
        dev.stop(0b110)
        load_sender(dev, 1, A, f1, bit)
        load_sender(dev, 2, B, f2, bit)
        dev.start(0b110, flush_mask=0b110)
        win, lose = (1, 2) if f1[0] < f2[0] else (2, 1)
        good += result(dev, win, 1) == [1] and result(dev, lose, 2) == [2, 1]
        log += [(*f, False) for f in sorted((f1, f2))]
    return good == len(pairs), f"{good} of {len(pairs)} rounds: lower identifier first, the other sent again"


def settled(trans, stop):
    """Drop pulses up to 100 ns. CANL moves between nominally 1 V and 2.3 V with a slope, and the analyzer
    is a digital input whose threshold lies between: it flickers for a sample or two at the edges."""
    out = trans[:1]
    for (t, v), (after, _) in zip(trans[1:], trans[2:] + [(stop, 0)]):
        if after - t > 100e-9 and v != out[-1][1]:
            out.append((t, v))
    return out


def differences(trans, stop, rate, log):
    """(frames decoded, how many differ from what was sent), from the first frame on."""
    bit = 16                                    # samples per bit are enough for the decoder
    got = [(f["id"], f["data"], f["ack"]) if f["crc_ok"] and f["stuff_ok"] and f["form_ok"] and not f["rtr"]
           else ("bad", f) for f in can_decode(to_clock_grid(trans, stop, bit * rate), bit)]
    wrong = sum(g != w for g, w in zip(got, log)) + max(0, len(got) - len(log))
    return len(got), wrong


def on_the_wire(la, rate, log):
    trans, stop = la.finish()
    raw = differences(trans["canl"], stop, rate, log)
    n, wrong = differences(settled(trans["canl"], stop), stop, rate, log)
    if not n and getattr(la, "short", 0):
        raise RuntimeError(f"the analyzer did not deliver the capture: it stopped after {la.short * 1e3:.0f} ms, "
                           "before the first whole frame")
    return n and not wrong, f"{n} frames decoded, {wrong} different from what was sent " \
        f"(pulses up to 100 ns ignored; without that {raw[1]} of {raw[0]} differ)"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", help="Pico 2 bridge serial port")
    ap.add_argument("--model", action="store_true")
    ap.add_argument("--mhz", type=float, default=60.0, help="chip clock the FPGA was built for")
    ap.add_argument("--la", help="sigrok driver, e.g. fx2lafw: also decode CANL from the analyzer")
    ap.add_argument("--la-rate", type=int, default=24_000_000, help="analyzer samples per second; not below 10 MS/s, where one sample is longer "
                    "than the 100 ns pulses that are ignored at the edges")
    ap.add_argument("--no-trigger", action="store_true",
                    help="record from the start: waiting for the trigger can lose the capture (BENCH.md)")
    ap.add_argument("--retries", type=int, default=0, help="repeat a check whose capture never arrived")
    ap.add_argument("--rates", type=int, nargs="+", default=[125_000, 250_000, 500_000, 1_000_000])
    ap.add_argument("--arb-max", type=int, default=250_000, help="highest bit rate of arbitration with ACK")
    ap.add_argument("--frames", type=int, default=200, help="random frames per check")
    ap.add_argument("--loop-ns", type=int, default=250, help="model only: transceiver delay, CAN TX to CAN RX")
    ap.add_argument("--vcd", default="can", help="capture file prefix")
    ap.add_argument("--report", default="can_report.md")
    a = ap.parse_args()
    if not (a.model or a.port):
        ap.error("give --port (hardware) or --model")
    clock_hz = int(a.mhz * 1e6)
    if a.model:
        dev = Tessera()
        dev.t.clock_hz = clock_hz
        bench = attach_model(Bench(), dev.model)
        for name, pin in (("tx_a", A[0]), ("rx_a", A[1]), ("tx_b", B[0]), ("rx_b", B[1])):
            bench.net(name, pin)
        bench.add(Transceivers(round(a.loop_ns * a.mhz / 1000)))
        la, chan = ModelLA(dev, clock_hz=clock_hz), A[1]
    else:
        dev = Tessera.serial(a.port, clock_hz=clock_hz, spi_hz=clock_hz // 8)
        la, chan = SigrokLA(a.la, a.la_rate, settle=0.12 if a.no_trigger else 0.25) if a.la else None, CANL
    dev.info()                                  # stops here if the FPGA is not loaded
    rng = random.Random(1)
    for rate in a.rates:
        bit = dev.clocks(rate)
        frames = CORNERS + [random_frame(rng) for _ in range(a.frames)]
        pairs = []
        while len(pairs) < a.frames:
            f1, f2 = random_frame(rng), random_frame(rng)
            if len(pairs) % 4 == 0:             # often only the last identifier bit differs
                f2 = (f1[0] ^ 1, f2[1])
            if f1[0] != f2[0]:
                pairs.append((f1, f2))
        tests = [("A to B", one_way, (A, B, bit, frames)), ("B to A", one_way, (B, A, bit, frames))]
        if rate <= a.arb_max:
            tests.append(("arbitration", arbitration, (bit, pairs)))
        else:
            tests.append(("arbitration without ACK", arbitration_no_ack, (bit, pairs)))
        for name, test, args in tests:
            label = f"{rate // 1000} kbit/s, {name}"
            for attempt in range(1, a.retries + 2):
                log, rows = [], []
                try:
                    clear(dev, 0, 1, 2)
                    dev.wait(20 * bit)
                    wire = la and test is not arbitration_no_ack
                    if wire:
                        la.arm({"canl": chan}, 0.25, f"{a.vcd}_{rate // 1000}k_{name.replace(' ', '_')}.vcd",
                               trigger=None if a.no_trigger else (chan, "f"))
                    rows.append((label, *test(dev, *args, log)))
                    if wire:
                        rows.append((f"{label}: CANL on the analyzer", *on_the_wire(la, rate, log)))
                except Exception as e:          # report it and go on with the next check
                    if getattr(la, "proc", None) and la.proc.poll() is None:
                        la.proc.kill()          # a stuck capture would keep the analyzer busy
                    rows.append((label, False, f"{type(e).__name__}: {e}"))
                # only a capture that never arrived is repeated, and only if the frames themselves were right
                if not (rows[0][1] and "did not deliver the capture" in rows[-1][2]):
                    break
            for row in rows:
                check(*row[:2], row[2] + (f" [{attempt} capture attempts]" if attempt > 1 and row is rows[-1] else ""))
    smoke.report(a.report, "CAN over two SN65HVD230 transceivers" + (" (chip model)" if a.model else ""))
    sys.exit(0 if all(ok for _, ok, _ in smoke.results) else 1)


if __name__ == "__main__":
    main()
