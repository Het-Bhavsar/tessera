# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
#
# A 10BASE-T station in one engine on the Verilog, host port silent after the set-up: ARP, ping
# and UDP echo. The PC's frames and the checks are written from the RFCs (tessera.netcheck), the
# wire from IEEE 802.3 (EthPhy, eth_decode). More cases in sdk/tests/test_ip_echo.py.

import os

import cocotb
from cocotb.triggers import ClockCycles

from tessera_host import prog, reset, start_bench

from tessera.bench import Bench
from tessera.decode import eth_decode
from tessera.devices import EthPhy
from tessera.netcheck import (arp_request, check_arp_reply, check_ping_reply, check_udp_reply, ping,
                              udp)
from tessera.protocols import IpEcho
from tessera.regs import R_IMEM_ADDR, R_IMEM_DATA

SRAM_ONLY = os.environ.get("FLOP") == "yes"
UI3, UO3, UO4 = 3, 11, 12
MAC, IP = bytes.fromhex("0200c0a80142"), bytes([192, 168, 1, 66])
PC, PCIP = bytes.fromhex("3c5282aa1b07"), bytes([192, 168, 1, 10])


@cocotb.test(skip=SRAM_ONLY)
async def test_ip_station_no_host(dut):
    """Link pulses, an ARP request, two pings, a UDP echo, the longest frame; and no answer to a
    frame with a wrong FCS, to another address, or one byte too long."""
    host = await reset(dut)
    await host.load(1, prog(IpEcho.program, DATA=IpEcho.DATA, BUF=IpEcho.BUF, MAX=IpEcho.MAX))
    data = IpEcho.image(UO3, UI3, MAC, IP, nlp_interval=50_000)
    await host.write(R_IMEM_ADDR, 1 << 8 | IpEcho.DATA)
    for k in range(0, len(data), 4):
        await host.write(R_IMEM_DATA, int.from_bytes(data[k:k + 4], "little"))
    await host.config(1, **IpEcho.regs(UO3, UI3))
    bench = Bench()
    bench.net("tp", UO3, push_pull=True)
    bench.net("tn", UO4, push_pull=True)
    bench.net("rd", UI3, pull=0)
    phy = bench.add(EthPhy("rd"))
    task = start_bench(dut, host, bench)
    await host.start(0b010)

    async def answers(frame, clocks=22_000, **kw):
        at = bench.now
        phy.send(frame, **kw)
        await ClockCycles(dut.clk, clocks)
        frames, _ = eth_decode(bench.trace["tp"][at:], bench.trace["tn"][at:])
        assert all(f["preamble_ok"] and f["fcs_ok"] and 2.3 <= f["tp_idl_bits"] <= 3.3 for f in frames)
        return [f["frame"][:-4] for f in frames]

    await ClockCycles(dut.clk, 120_000)
    _, pulses = eth_decode(bench.trace["tp"], bench.trace["tn"])
    assert [w for _, w in pulses] == [6, 6], pulses                    # 100 ns, every 50,000 clocks
    a, = await answers(arp_request(PC, PCIP, IP))
    check_arp_reply(a, PC, PCIP, MAC, IP)
    for n in (56, 3):
        q = ping(PC, MAC, PCIP, IP, 0x1234, n, bytes(range(n)))
        a, = await answers(q)
        check_ping_reply(a, q)
    q = udp(PC, MAC, PCIP, IP, 40000, 7, b"hello, chip")
    assert await answers(q, corrupt=True) == []
    assert await answers(ping(PC, MAC, PCIP, bytes([192, 168, 1, 67]), 1, 1, b"")) == []
    a, = await answers(q)
    check_udp_reply(a, q)
    n = IpEcho.MAX - 4 - 42
    assert await answers(ping(PC, MAC, PCIP, IP, 7, 2, bytes(n + 1)), clocks=35_000) == []
    q = ping(PC, MAC, PCIP, IP, 7, 1, bytes(i * 7 & 255 for i in range(n)))
    a, = await answers(q, clocks=35_000)
    check_ping_reply(a, q)
    task.kill()
