# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
#
# Golden-model lockstep: random programs, random configuration, random pin activity
# and random host traffic. Every clock the RTL state of engine 0 is compared with
# sdk/tessera/engine_model.py. RTL only (reads internal signals); skipped at gate level.

import os
import random
import sys

import cocotb
from cocotb.triggers import ClockCycles, FallingEdge

from tessera_host import E_CCFG, E_CINIT, E_CPOLY, E_CXOR, E_LC, E_LCDIV, E_MASK, E_PIN, \
    E_SHIFT, E_SIDE, ereg, reset

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "sdk"))
from tessera.engine_model import EngineInputs, EngineModel  # noqa: E402
from tessera.asm import assemble  # noqa: E402

SEED = int(os.environ.get("LOCKSTEP_SEED", "2026"))
PROGRAMS = int(os.environ.get("LOCKSTEP_PROGRAMS", "30"))


def scope(dut, path):
    h = dut.user_project
    for part in path.split("."):
        h = getattr(h, part) if "[" not in part else h._id(part, extended=False)
    return h


def random_program(rng, length):
    """Random but live programs: mostly forward control flow, short delays, reachable times."""
    words = [(12 << 27) | 1]                           # lc on, so OUT line can drain
    for idx in range(1, length - 1):
        op = rng.choices(range(16), weights=[6, 3, 4, 10, 12, 5, 5, 10, 10, 12, 4, 4, 2, 3, 9, 9])[0]
        ds = rng.getrandbits(5) if rng.random() < 0.15 else rng.getrandbits(1)
        f3 = rng.getrandbits(3)
        if op == 0:                                    # jmp: forward, or rarely back
            tgt = rng.randrange(idx + 1, length) if rng.random() < 0.85 else rng.randrange(idx + 1)
            args = (f3 << 19) | tgt
        elif op == 1:                                  # wait on a real source
            args = (rng.getrandbits(1) << 21) | (rng.randrange(6) << 18) | rng.randrange(24)
        elif op == 2:                                  # waitt, short steps
            args = rng.randrange(40)
        elif op == 3:                                  # in (src 7 = decoded line bits)
            args = (f3 << 19) | rng.getrandbits(5)
        elif op == 4:                                  # out, never to pc
            args = (rng.choice([0, 1, 2, 3, 4, 6, 7]) << 19) | rng.getrandbits(5)
        elif op in (5, 6):                             # mostly non-blocking so programs keep moving
            args = (rng.getrandbits(1) << 21) | (int(rng.random() < 0.2) << 20)
        elif op == 7:                                  # mov, never to pc or t (t could land far away)
            args = (rng.choice([0, 1, 2, 3, 4, 6]) << 19) | (rng.randrange(3) << 17) \
                | (rng.getrandbits(3) << 14)
        elif op == 8:
            imm = rng.randrange(60) if f3 in (4, 7) else rng.getrandbits(16)
            args = (f3 << 19) | imm
        elif op == 9:
            args = (rng.randrange(8) << 19) | (rng.getrandbits(2) << 17) | rng.getrandbits(16)
        elif op == 12:
            args = rng.choice([1, 1, 3, 0, 0x13, 0x11, 0x10, 0x12])
        elif op == 13:
            args = (rng.getrandbits(1) << 21) | rng.getrandbits(3)
        elif op in (14, 15):                           # ld / st: any base, size, increment, source
            base, byte = rng.randrange(4), rng.getrandbits(1)
            # Mostly above the program; sometimes anywhere, so programs also rewrite themselves.
            # Base 3 of st writes this engine's own configuration.
            imm = rng.getrandbits(10) | (0x100 if byte else 0x40) * int(rng.random() < 0.9)
            if op == 15 and base == 3:
                byte, imm = 0, rng.choice([3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13])
            args = (base << 20) | (byte << 19) | (rng.getrandbits(1) << 18) \
                | (rng.getrandbits(3) << 14) | (imm & 0x3FF)
        else:
            args = 0
        words.append((op << 27) | (ds << 22) | args)
    words.append(0)                                    # jmp 0: loop the whole program
    return words


# Straight-line program that completes every sub-operation once (no blocking paths),
# run first so coverage never depends on luck.
COVERAGE_PROGRAM = """
        lc rxon
        jmp c1
c1:     jmp !x, c2
c2:     jmp x--, c3
c3:     jmp !y, c4
c4:     jmp y--, c5
c5:     jmp x!=y, c6
c6:     jmp pin, c7
c7:     jmp !osre, c8
c8:     in pins, 1
        in x, 1
        in y, 1
        in isr, 1
        in osr, 1
        in now, 1
        in null, 1
        out pins, 1
        out x, 1
        out y, 1
        out null, 1
        out pindirs, 1
        out crc, 1
        out line, 1
        set pins, 1
        set x, 5
        set y, 6
        set pindirs, 1
        set t, 3
        set xhi, 7
        set yhi, 8
        set tadd, 2
        mov pins, x
        mov x, y
        mov y, ~x
        mov isr, ::x
        mov osr, y
        mov pindirs, x
        add x, 3
        sub y, 1
        and x, 255
        or y, 16
        xor x, 85
        shl y, 3
        shr x, 2
        stamp
        crcinit
        evt set 1
        evt clr 1
        wait 0 gpio 31             ; virtual pin 31 is always 0
        waitt 0
        push noblock
        pull noblock
        in line, 1
        add x, y
        sub y, x
        and x, y
        or  y, x
        xor x, y
        st  [200], x
        st  [x++ + 128], y
        st  [y + 128], now
        stb [801], x
        stb [x + 512], isr
        stb [y++ + 512], osr
        st  cfg.cxor, x
        ld  x, [200]
        ldb y, [801]
        ld  isr, [x + 128]
        ld  osr, [y++ + 128]
        ldb x, [x + 512]
        ldb y, [y + 512]
        jmp 0
"""

COVERAGE_CONFIG = {
    "pin": 9 | 1 << 5 | 3 << 10 | 9 << 15 | 1 << 20 | 3 << 23,
    "side": 0, "shift": 0b11, "lc": 0b10 | (0 << 16) | (31 << 21),   # NRZ, 1 chip, no TX pin
    "lcdiv": 1 | 3 << 16, "cpoly": 0x1021, "cinit": 0xFFFF, "ccfg": 15, "cxor": 0,
}


def random_config(rng):
    return {
        "pin": rng.randrange(24) | rng.randrange(25) << 5 | rng.randrange(24) << 10
        | rng.randrange(24) << 15 | rng.getrandbits(3) << 20 | rng.randrange(24) << 23,
        "side": rng.randrange(24) | rng.randrange(5) << 5 | rng.randrange(24) << 8,
        "shift": (rng.getrandbits(2) | int(rng.random() < 0.2) << 2 | int(rng.random() < 0.2) << 3
                  | rng.getrandbits(12) << 4),
        "lc": rng.getrandbits(32),
        "lcdiv": rng.randrange(6) | rng.getrandbits(12) << 16,
        "cpoly": rng.getrandbits(32),
        "cinit": rng.getrandbits(32),
        "ccfg": rng.getrandbits(6),
        "cxor": rng.getrandbits(32),
    }


class Lockstep:
    STATE = EngineModel.STATE

    def __init__(self, dut):
        self.dut = dut
        self.e = scope(dut, "eng[0].u_engine")
        self.m = scope(dut, "eng[0].u_imem")
        self.model = EngineModel(aw=int(dut.user_project.IMEM_AW.value))
        self.cycles = 0
        self.mismatch = None
        self.running = True
        self.exec_cycles = 0
        self.commits = [0] * 16
        self.subops = set()
        self.prev = None

    def inputs(self):
        e = self.e
        cfg = {k: int(getattr(e, f"cfg_{n}").value) for k, n in
               (("pin", "pin"), ("side", "side"), ("shift", "shift"), ("lc", "lc"),
                ("lcdiv", "lcdiv"), ("cpoly", "crc_poly"), ("cinit", "crc_init"),
                ("ccfg", "crc_cfg"), ("cxor", "crc_xor"))}
        return EngineInputs(
            enable=int(e.enable.value), restart=int(e.restart.value), flush=int(e.flush.value),
            imem_wr=int(e.imem_wr.value), host_wr=int(e.host_wr.value),
            imem_waddr=int(self.m.waddr.value), imem_wdata=int(self.m.wdata.value),
            now=int(e.now.value), pins_in=int(e.pins_in.value), evt_in=int(e.evt_in.value),
            cfg=cfg, tx_push=int(e.tx_push.value), tx_wdata=int(e.tx_wdata.value),
            rx_pop=int(e.rx_pop.value))

    def compare(self, cfg):
        e, md = self.e, self.model
        got = {k: int(getattr(e, k).value) for k in self.STATE}
        want = {k: getattr(md, k) for k in self.STATE}
        if md.fv:
            # The fetch runs one word ahead, so it can read a word the host never wrote (X in the
            # SRAM model). That is only allowed for unwritten addresses, and such a word must never
            # reach IR (IR is compared as part of STATE and would fail to convert).
            v = e.instr.value
            if v.is_resolvable:
                got["instr"], want["instr"] = int(v), md.instr
            elif md.fpc in md.written:
                got["instr"], want["instr"] = "X", md.instr
        got["lc_can_push17"], want["lc_can_push17"] = int(e.u_lc.cnt.value) + 17 <= 32, md.lc.can_push(17)
        for k in ("rbuf", "rcnt", "active", "eof", "err"):
            got["rx_" + k], want["rx_" + k] = int(getattr(e.u_rx, k).value), getattr(md.rx, k)
        op_ = md.ir >> 27                        # IR's one-hot opcode register must match its opcode
        if md.ir_v:                              # (without one, IR may hold a word loaded by ld)
            got["ir_oh"], want["ir_oh"] = int(e.ir_oh.value), (1 << op_) if op_ < 16 else 0
            # IR's one-hot source register: IN takes its source from [21:19], the others from [16:14]
            src_ = (md.ir >> (19 if op_ == 3 else 14)) & 7
            sel_ = {(6, True): 0, (7, True): 1 << 8}.get((src_, op_ == 3), 1 << src_)
            got["ir_src"], want["ir_src"] = int(e.ir_src.value), sel_
        got["crc"], want["crc"] = int(e.u_crc.crc.value), md.crc.crc
        got["crc_cnt"], want["crc_cnt"] = int(e.u_crc.cnt.value), md.crc.cnt
        got["lc_line"], want["lc_line"] = int(e.u_lc.line.value), md.lc.line
        got["lc_cnt"], want["lc_cnt"] = int(e.u_lc.cnt.value), md.lc.cnt
        got["lc_sbuf"], want["lc_sbuf"] = int(e.u_lc.sbuf.value), md.lc.sbuf
        got["tx_count"], want["tx_count"] = int(e.u_txf.count.value), md.txf.count
        got["rx_count"], want["rx_count"] = int(e.u_rxf.count.value), md.rxf.count
        got["rx_dout"], want["rx_dout"] = int(e.rx_rdata.value), md.rxf.dout   # through the landing register
        pout, poe = md.pins(cfg)
        got["pins_out"], want["pins_out"] = int(e.pins_out.value), pout
        got["pins_oe"], want["pins_oe"] = int(e.pins_oe.value), poe
        bad = {k: (got[k], want[k]) for k in got if got[k] != want[k]}
        return bad

    async def run(self):
        while self.running:
            await FallingEdge(self.dut.clk)
            i = self.inputs()
            bad = self.compare(i.cfg)
            if bad and self.mismatch is None:
                self.mismatch = (self.cycles, bad, f"instr={self.model.instr:08x}", self.prev)
            md = self.model
            self.prev = dict(instr=hex(md.instr), pc=md.ir_pc, ir=hex(md.ir), osr_cnt=md.osr_cnt, lc_cnt=md.lc.cnt,
                             lc_en=md.lc_en, tx=md.txf.count, crc_cnt=md.crc.cnt,
                             shift=hex(i.cfg["shift"]), lc=hex(i.cfg["lc"]), tx_push=i.tx_push,
                             enable=i.enable, restart=i.restart, flush=i.flush, imem_wr=i.imem_wr,
                             rtl_can_push=str(self.e.lc_can_push.value), 
                             rtl_stall=str(self.e.stall.value), rtl_instr=str(self.e.instr.value),
                             rtl_oh=str(self.e.ir_oh.value), rtl_f3=str(self.e.ir_f3.value), rtl_n=str(self.e.n.value),
                             rtl_lc_pn=str(self.e.u_lc.pn.value), rtl_lc_cnt=str(self.e.u_lc.cnt.value), rtl_commit=str(self.e.commit.value))
            was_exec = i.enable and self.model.ir_v and self.model.dcnt == 0
            op = self.model.ir >> 27
            self.model_prev_instr = self.model.ir
            rtl_st = (int(self.e.st_off.value), int(self.e.st_data.value)) if int(self.e.st_cfg.value) else None
            self.model.step(i)
            want = self.model.st_cfg
            if rtl_st != want and self.mismatch is None:   # what `st cfg.NAME` writes, and when
                self.mismatch = (self.cycles, {"st_cfg": (rtl_st, want)}, f"ir={op}", self.prev)
            if was_exec and not self.model.stalled and not i.restart and op < 16:
                self.exec_cycles += 1
                self.commits[op] += 1
                ins = self.model_prev_instr
                self.subops.add((op, (ins >> 19) & 7))
                if op == 9 and (ins >> 17) & 1:
                    self.subops.add((op, 8 + ((ins >> 19) & 7)))   # ALU with a register operand
            self.cycles += 1


@cocotb.test(skip=os.environ.get("GATES") == "yes")
async def test_lockstep_random_programs(dut):
    rng = random.Random(SEED)
    host = await reset(dut)
    # SRAM keeps its contents across reset; earlier tests in the same simulation leave longer
    # programs behind, and the engine prefetches past the end of a program. The model starts
    # from an empty memory, so clear engine 0's memory first.
    aw = (await host.read(0x0B) >> 8) & 0xF                # CAPS: program address bits
    await host.write(0x08, 0)
    for _ in range(1 << aw):
        await host.write(0x09, 0)
    dut.rst_n.value = 0                                    # reset again: the model starts here
    await ClockCycles(dut.clk, 10)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 4)
    ls = Lockstep(dut)
    cocotb.start_soon(ls.run())

    async def wiggle():                                # random activity on input pins
        while ls.running:
            await ClockCycles(dut.clk, rng.randrange(3, 40))
            for b in range(3, 8):
                host.set_ui(b, rng.getrandbits(1))
            dut.uio_in.value = rng.getrandbits(8)
    cocotb.start_soon(wiggle())

    patches = 0
    for p in range(PROGRAMS):
        await host.write(0x07, 0)                      # stop engine 0
        cfg = COVERAGE_CONFIG if p == 0 else random_config(rng)
        for name, off in (("pin", E_PIN), ("side", E_SIDE), ("shift", E_SHIFT), ("lc", E_LC),
                          ("lcdiv", E_LCDIV), ("cpoly", E_CPOLY), ("cinit", E_CINIT),
                          ("ccfg", E_CCFG), ("cxor", E_CXOR)):
            await host.write(ereg(0, off), cfg[name])
        await host.write(ereg(0, E_MASK), rng.getrandbits(24))
        words = assemble(COVERAGE_PROGRAM) if p == 0 else random_program(rng, rng.randrange(6, 17))
        await host.write(0x08, 0)
        for w in words:
            await host.write(0x09, w)
        await host.start(0b0001)
        for _ in range(12):                            # random host traffic while it runs
            await ClockCycles(dut.clk, rng.randrange(50, 400))
            r = rng.random()
            if r < 0.4:
                await host.write(ereg(0, 0), rng.getrandbits(32))
            elif r < 0.7:
                await host.read(ereg(0, 1))
            elif r < 0.8:
                await host.write(0x0A, rng.getrandbits(8))
            elif r < 0.9:
                # hot patch: rewrite one word of the program while the engine is running it
                # (the write takes the memory port for a clock; the engine refetches)
                await host.write(0x08, rng.randrange(len(words)))
                await host.write(0x09, random_program(rng, 3)[1])   # one random instruction
                patches += 1
            elif r < 0.95:
                await host.start(0b0001)
            else:                                      # flush the FIFOs, with or without a restart
                await host.write(0x07, 1 | (rng.getrandbits(1) << 8) | (1 << 16))
        assert ls.mismatch is None, f"program {p}: RTL != model at cycle {ls.mismatch}"
        dut._log.info(f"program {p}: {len(words)} words, lockstep ok "
                      f"({ls.cycles} cycles, {ls.exec_cycles} instructions completed)")
    ls.running = False
    names = ["jmp", "wait", "waitt", "in", "out", "push", "pull", "mov", "set", "alu",
             "stamp", "crcinit", "lc", "evt", "ld", "st"]
    cover = dict(zip(names, ls.commits))
    dut._log.info(f"instructions completed per opcode: {cover}")
    dut._log.info(f"program words rewritten while the engine ran: {patches}")
    assert patches >= PROGRAMS // 2, "too few hot patches for a meaningful check"
    missing = [k for k, v in cover.items() if v < 20]
    assert not missing, f"coverage too low for {missing}"
    need = {(0, c) for c in range(8)} | {(9, f) for f in range(7)} | {(3, s) for s in range(8)} \
        | {(4, d) for d in (0, 1, 2, 3, 4, 6, 7)} | {(8, d) for d in range(8)} \
        | {(7, d) for d in (0, 1, 2, 3, 4, 6)} | {(9, 8 + f) for f in range(5)} \
        | {(14, b) for b in range(6)} | {(15, b) for b in range(7)}
    lacking = sorted(need - ls.subops)
    dut._log.info(f"sub-operations covered: {len(need) - len(lacking)}/{len(need)}")
    if os.environ.get("FLOP") == "yes":
        # The 16-word fallback memory cannot hold the directed coverage program, so the
        # sub-operation coverage goal applies to the shipping (SRAM) build only. The
        # every-clock RTL == model comparison above still ran on every program.
        return
    assert not lacking, f"sub-operations never completed (op, field): {lacking}"
