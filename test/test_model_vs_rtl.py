# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
#
# The SDK's chip model (sdk/tessera/chip_model.py) against the chip: the same program,
# configuration and data run on both, and the output pins must match clock for clock from
# the first edge. Data is queued before the engine starts, so the waveform depends only on
# the chip, not on host timing. Ports only: this also runs at gate level.

import os
import sys

import cocotb
from cocotb.triggers import ClockCycles

from tessera_host import PinRecorder, lccfg, pincfg, prog, reset, shiftcfg, sidecfg

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "sdk"))
from tessera import ModelTransport, Tessera  # noqa: E402
from tessera.sim import Recorder  # noqa: E402

UO1, UO2, UO3 = 9, 10, 11


def scenarios():
    words = [0xFFFF00FF, 0x7E7E1234]
    for code in ("nrz", "nrzi", "manchester", "diffman", "bmc", "miller"):
        yield (f"line {code}", "line/stream.tas", {},
               dict(shift=shiftcfg(out_right=1, autopull=1, pull_th=32), lc=lccfg(code, UO3),
                    lcdiv=3, mask=1 << UO3), words, [UO3], 64 * 2 * 3 + 100)
    yield ("USB-style stuffing + NRZI", "line/stream.tas", {},
           dict(shift=shiftcfg(out_right=1, autopull=1, pull_th=32),
                lc=lccfg("nrzi", UO3, idle=1, stuff_n=6), lcdiv=5, mask=1 << UO3),
           words, [UO3], 80 * 5 + 100)
    yield ("UART TX", "uart/tx.tas", {"BIT": 20},
           dict(pin=pincfg(out_base=UO1, out_count=1, set_base=UO1, set_count=1),
                shift=shiftcfg(out_right=1), mask=1 << UO1), [0x55, 0xA3], [UO1], 2 * 11 * 20 + 50)
    for mode in range(4):
        cpol, cpha = mode >> 1, mode & 1
        yield (f"SPI mode {mode}", "spi/host_cpha1.tas" if cpha else "spi/host.tas",
               {"HALF": 6, "CPOL": cpol},
               dict(pin=pincfg(out_base=UO1, out_count=1, in_base=4), side=sidecfg(base=UO2, bits=1),
                    shift=shiftcfg(in_right=0, out_right=0, autopush=1, autopull=1, push_th=8, pull_th=8),
                    mask=(1 << UO1) | (1 << UO2)), [0xA5 << 24, 0x3C << 24], [UO1, UO2], 2 * 8 * 12 + 60)


def from_first_edge(traces):
    """Align on the first clock where any recorded pin changes; return the aligned traces."""
    n = min(len(t) for t in traces)
    first = next((i for i in range(1, n) if any(t[i] != t[i - 1] for t in traces)), None)
    assert first is not None, "no activity on the recorded pins"
    return [t[first:] for t in traces]


@cocotb.test()
async def test_chip_model_matches_rtl(dut):
    for name, program, defines, cfg, data, pins, clocks in scenarios():
        # ---- RTL (or gate level) ----
        host = await reset(dut)
        recs = [PinRecorder(dut, p) for p in pins]
        await host.load(0, prog(program, **defines))
        await host.config(0, **cfg)
        for w in data:
            await host.push(0, w)
        for r in recs:
            cocotb.start_soon(r.run())
        await host.start(0b0001)
        await ClockCycles(dut.clk, clocks)
        for r in recs:
            r.running = False
        rtl = from_first_edge([r.samples for r in recs])

        # ---- chip model ----
        dev = Tessera(ModelTransport(access_clocks=1))
        dev.load(0, program, **defines)
        dev.configure(0, **cfg)
        for w in data:
            dev.push(0, w)
        rec = Recorder(dev.model, {p: p for p in pins})
        dev.start(0b0001)
        dev.wait(clocks)
        model = from_first_edge([rec[p] for p in pins])

        n = min(len(rtl[0]), len(model[0])) - 20
        for p, a, b in zip(pins, rtl, model):
            if a[:n] != b[:n]:
                i = next(k for k in range(n) if a[k] != b[k])
                raise AssertionError(f"{name}: pin {p} differs {i} clocks after the first edge")
        dut._log.info(f"{name}: chip model == RTL for {n} clocks on pins {pins}")
