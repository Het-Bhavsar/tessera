# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Protocols added on 18 Dec 2026 as firmware only (WS2812, DMX512, 1-Wire, DALI, NEC IR), run
on the whole-chip model against the device models in tessera.devices. DALI and NEC run at
1/20 of their real durations to keep the suite short; `tests/full_scale_trial.py` runs them at
full scale."""

from tessera import Tessera
from tessera.bench import Bench, attach_model
from tessera.devices import (DaliGear, DmxReceiver, IrReceiver, NecRemote, OneWireDevice,
                             Ws2812Chain, crc8_maxim)
from tessera.protocols import Dali, DmxRx, DmxTx, NecRx, NecTx, OneWire, Ws2812
from tessera.regs import ui, uio, uo


def board():
    dev = Tessera()
    return dev, attach_model(Bench(), dev.model)


def test_ws2812_chain():
    dev, b = board()
    b.net("din", uo(1), push_pull=True)
    leds = b.add(Ws2812Chain("din", 3))
    w = Ws2812(dev, 0, uo(1))
    for colors in ([(255, 0, 0), (0, 255, 0), (0, 0, 255)], [(9, 8, 7)] * 3):
        w.show(colors)
        assert leds.frames[-1] == colors
    assert leds.errors == []


def test_dmx512_send_and_receive():
    dev, b = board()
    b.net("dmx", [uo(1), ui(3)], push_pull=True)
    model = b.add(DmxReceiver("dmx"))
    DmxTx(dev, 0, uo(1))
    DmxRx(dev, 1, ui(3))
    slots = bytes([0, 1, 0x80, 0xFF, 0x55])
    words, got = DmxTx.words(slots, start_code=0xCC), []
    for _ in range(2000):                           # BREAK + start code + 5 slots = 7 words
        if not words and len(got) >= 7:
            break
        if dev.status(1)["rx_count"]:
            got.append(dev.pop(1))
        elif words and dev.status(0)["tx_count"] < 2:
            dev.push(0, words.pop(0))
    pk = [p for p in DmxRx.packets(got) if p[0] is not None]
    assert pk == [(0xCC, slots, 0)]
    assert [(p[0], bytes(p[1])) for p in model.packets if p[0] is not None] == [(0xCC, slots)]
    assert model.errors == []


def test_onewire_rom_scratchpad_crc():
    dev, b = board()
    b.net("dq", uio(0))
    d = b.add(OneWireDevice("dq", temp_c16=0x0550))         # 85.0 degrees C
    ow = OneWire(dev, 0, uio(0))
    assert ow.read_rom() == (True, d.rom, True)
    present, sp, ok = ow.read_scratchpad()
    assert present and ok and sp == d.scratch and sp[:2] == b"\x50\x05"
    assert crc8_maxim(b"123456789") == 0xA1
    assert d.errors == []


def test_onewire_no_device():
    dev, b = board()
    b.net("dq", uio(0))
    ow = OneWire(dev, 0, uio(0))
    assert ow.transaction()[0] is False


def test_dali_queries():
    dev, b = board()
    b.net("tx", uo(1), push_pull=True)
    b.net("rx", ui(3), push_pull=True)
    dl = Dali(dev, 0, uo(1), ui(3), time_scale=20)
    g = b.add(DaliGear("tx", "rx", short=5, te=dl.te))
    assert dl.query(5, 0x91) == 0xFF
    dl.dapc(5, 0x42)
    assert dl.query(5, 0xA0) == 0x42
    dl.command(None, 0x05)                                  # broadcast RECALL MAX LEVEL
    assert dl.query(5, 0xA0) == 254
    assert dl.query(7, 0xA0) is None
    assert g.errors == []


def test_nec_send_and_receive():
    dev, b = board()
    b.net("led", uo(1), push_pull=True)
    b.net("ir", ui(3), push_pull=True)
    ir = b.add(IrReceiver("led", time_scale=20))
    remote = b.add(NecRemote("ir", time_scale=20))
    tx = NecTx(dev, 0, uo(1), time_scale=20)
    rx = NecRx(dev, 1, ui(3), time_scale=20)
    remote.send(0xA5, 0x0F)
    remote.repeat()
    tx.send(0x01, 0xFE)
    assert rx.receive(2) == [(0xA5, 0x0F, True), ("repeat",)]
    while not ir.codes:
        dev.wait(5000)
    assert ir.codes == [(0x01, 0xFE, True)] and ir.errors == []
    assert all(36_000 <= f <= 40_000 for f in ir.carrier_hz())
