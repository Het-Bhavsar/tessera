"""tessera.asm - the Tessera assembler and disassembler (ISA v0, docs/isa.md).

    from tessera.asm import assemble, assemble_file, disassemble
    words = assemble(source_text, defines={"BIT": 521})
    words = assemble_file("uart/tx.tas", BIT=521)        # bundled program, or any path
    print(disassemble(words[0]))

Command line:  tessera asm FILE.tas [-D NAME=VALUE ...] [--list]

Syntax (one instruction per line, ';' comments; expressions are Python integer expressions):

    .side_set N          side-set bits (0-4); must match the engine's SIDECFG
    .define NAME expr    constant
    label:
    <instr> [side V] [[D]]

Instructions:
    jmp [cond,] target       cond: !x x-- !y y-- x!=y pin !osre
    wait pol src [idx]       src: gpio pin evt lcidle crcidle txready
                             gpio 24-31 = status: rxeof rxerr rxactive rxbits lcidle crcbusy txempty
    waitt imm16              wait until now >= T, then T += imm16
    in src, n                src: pins x y isr osr now null line   (n 1-32; line = decoded RX bits)
    out dst, n               dst: pins x y null pindirs pc crc line (n 1-32)
    push [iffull] [block|noblock]
    pull [ifempty] [block|noblock]
    mov dst, [~|::]src       dst: pins x y isr osr t pindirs pc
                             src: pins x y isr osr now crc stamp
    set dst, imm16           dst: pins x y pindirs t(=now+imm) xhi yhi tadd(T+=imm)
    add|sub|and|or|xor|shl|shr x|y, imm16
    stamp                    ISR = time of the last edge on the edge pin
    crcinit
    lc on|off|flush          transmitter
    lc rxon|rxoff|rxclr      receiver (rxon also clears)
    evt set|clr idx
    nop
"""

import os
import re

OPS = {
    "jmp": 0, "wait": 1, "waitt": 2, "in": 3, "out": 4, "push": 5, "pull": 6,
    "mov": 7, "set": 8, "alu": 9, "stamp": 10, "crcinit": 11, "lc": 12, "evt": 13,
}
JMP_COND = {"": 0, "!x": 1, "x--": 2, "!y": 3, "y--": 4, "x!=y": 5, "pin": 6, "!osre": 7}
WAIT_SRC = {"gpio": 0, "pin": 1, "evt": 2, "lcidle": 3, "crcidle": 4, "txready": 5}
IN_SRC = {"pins": 0, "x": 1, "y": 2, "isr": 3, "osr": 4, "now": 5, "null": 6, "line": 7}
OUT_DST = {"pins": 0, "x": 1, "y": 2, "null": 3, "pindirs": 4, "pc": 5, "crc": 6, "line": 7}
MOV_DST = {"pins": 0, "x": 1, "y": 2, "isr": 3, "osr": 4, "t": 5, "pindirs": 6, "pc": 7}
MOV_SRC = {"pins": 0, "x": 1, "y": 2, "isr": 3, "osr": 4, "now": 5, "crc": 6, "stamp": 7}
SET_DST = {"pins": 0, "x": 1, "y": 2, "pindirs": 3, "t": 4, "xhi": 5, "yhi": 6, "tadd": 7}
ALU_OPS = {"add": 0, "sub": 1, "and": 2, "or": 3, "xor": 4, "shl": 5, "shr": 6}


class AsmError(Exception):
    pass


def _strip(line):
    # ';' starts a comment. ('//' is NOT a comment: it is integer division in expressions.)
    return line.split(";")[0].strip()


def assemble(src, defines=None):
    """Return a list of 32-bit instruction words. `defines` are constants available to
    expressions, like `.define` lines at the top of the file."""
    defines = dict(defines or {})
    labels = {}
    sideset = 0
    body = []

    # pass 1: labels and directives
    for lineno, raw in enumerate(src.splitlines(), 1):
        line = _strip(raw)
        if not line:
            continue
        if line.startswith(".side_set"):
            try:
                sideset = int(line.split()[1], 0)
            except (IndexError, ValueError):
                raise AsmError(f"line {lineno}: .side_set needs a number 0-4") from None
            if not 0 <= sideset <= 4:
                raise AsmError(f"line {lineno}: side_set must be 0-4")
            continue
        if line.startswith(".define"):
            try:
                _, name, expr = line.split(None, 2)
            except ValueError:
                raise AsmError(f"line {lineno}: .define needs a name and a value") from None
            defines[name] = _eval(expr, defines, {}, lineno)
            continue
        while ":" in line.split()[0]:
            label, _, rest = line.partition(":")
            labels[label.strip()] = len(body)
            line = rest.strip()
            if not line:
                break
        if line:
            body.append((lineno, line))

    words = []
    for lineno, line in body:
        try:
            words.append(_encode(line, lineno, defines, labels, sideset))
        except (IndexError, KeyError, ValueError):
            # a missing or misspelt operand: say which line, not where the assembler tripped
            raise AsmError(f"line {lineno}: cannot read '{line}' (missing or unknown operand)") from None
    return words


# virtual pins 24-31 (for `wait pol gpio NAME` and JMP_PIN)
VPINS = {"RXEOF": 24, "RXERR": 25, "RXACTIVE": 26, "RXBITS": 27, "LCIDLE": 28, "CRCBUSY": 29,
         "TXEMPTY": 30}


def _eval(expr, defines, labels, lineno):
    names = dict(VPINS)
    names.update(defines)
    names.update(labels)
    try:
        return int(eval(expr, {"__builtins__": {}}, names))
    except Exception as exc:
        raise AsmError(f"line {lineno}: cannot evaluate '{expr}': {exc}") from None


def _encode(line, lineno, defines, labels, sideset):
    side = None
    delay = 0
    m = re.search(r"\[([^\]]+)\]\s*$", line)
    if m:
        delay = _eval(m.group(1), defines, labels, lineno)
        line = line[: m.start()].strip()
    m = re.search(r"\bside\s+(\S+)\s*$", line)
    if m:
        side = _eval(m.group(1), defines, labels, lineno)
        line = line[: m.start()].strip()

    dbits = 5 - sideset
    if not 0 <= delay < (1 << dbits):
        raise AsmError(f"line {lineno}: delay {delay} does not fit in {dbits} bits")
    if side is None:
        if sideset:
            raise AsmError(f"line {lineno}: .side_set {sideset} needs 'side V' on every instruction")
        side = 0
    elif not sideset:
        raise AsmError(f"line {lineno}: 'side' needs a .side_set line first")
    if not 0 <= side < (1 << sideset) and sideset:
        raise AsmError(f"line {lineno}: side value {side} does not fit")
    ds = (side << dbits) | delay

    parts = line.replace(",", " , ").split()
    if not parts:
        raise AsmError(f"line {lineno}: no instruction")
    mnem = parts[0].lower()
    args = [a for a in " ".join(parts[1:]).split(",")]
    args = [a.strip() for a in args if a.strip()]
    ev = lambda e: _eval(e, defines, labels, lineno)

    def word(op, payload):
        return ((op & 0x1F) << 27) | ((ds & 0x1F) << 22) | (payload & 0x3FFFFF)

    def nfield(e):
        n = ev(e)
        if not 1 <= n <= 32:
            raise AsmError(f"line {lineno}: bit count {n} not in 1-32")
        return n & 0x1F

    def imm(e):
        v = ev(e)
        if not 0 <= v <= 0xFFFF:
            raise AsmError(f"line {lineno}: immediate {v} not in 0-65535")
        return v

    def ranged(e, hi, what):
        v = ev(e)
        if not 0 <= v <= hi:
            raise AsmError(f"line {lineno}: {what} {v} not in 0-{hi}")
        return v

    def count(items, lo, hi=None):
        hi = lo if hi is None else hi
        if not lo <= len(items) <= hi:
            want = f"{lo}" if lo == hi else f"{lo} to {hi}"
            raise AsmError(f"line {lineno}: '{mnem}' takes {want} operand(s), got {len(items)}")

    def lookup(table, key):
        if key not in table:
            raise AsmError(f"line {lineno}: unknown operand '{key}' (expected one of {sorted(table)})")
        return table[key]

    if mnem == "nop":
        count(args, 0)
        return word(OPS["mov"], (1 << 19) | (1 << 14))  # mov x, x
    if mnem == "jmp":
        count(args, 1, 2)
        cond = "" if len(args) == 1 else args[0].lower()
        return word(OPS["jmp"], (lookup(JMP_COND, cond) << 19) | ranged(args[-1], 0xFF, "jump target"))
    if mnem == "wait":
        toks = " ".join(parts[1:]).split()
        count(toks, 2, 3)
        pol = ev(toks[0])
        if pol not in (0, 1):
            raise AsmError(f"line {lineno}: wait polarity must be 0 or 1")
        src = lookup(WAIT_SRC, toks[1].lower())
        idx = ranged(toks[2], 0x1F, "wait index") if len(toks) > 2 else 0
        return word(OPS["wait"], (pol << 21) | (src << 18) | idx)
    if mnem == "waitt":
        count(args, 1)
        return word(OPS["waitt"], imm(args[0]))
    if mnem == "in":
        count(args, 2)
        return word(OPS["in"], (lookup(IN_SRC, args[0].lower()) << 19) | nfield(args[1]))
    if mnem == "out":
        count(args, 2)
        return word(OPS["out"], (lookup(OUT_DST, args[0].lower()) << 19) | nfield(args[1]))
    if mnem in ("push", "pull"):
        flags = [p.lower() for p in parts[1:]]
        allowed = ("iffull" if mnem == "push" else "ifempty", "block", "noblock")
        for f in flags:
            if f not in allowed:
                raise AsmError(f"line {lineno}: unknown '{mnem}' flag '{f}' (expected {', '.join(allowed)})")
        cond = ("iffull" in flags) if mnem == "push" else ("ifempty" in flags)
        block = "noblock" not in flags
        return word(OPS[mnem], (int(cond) << 21) | (int(block) << 20))
    if mnem == "mov":
        count(args, 2)
        dst = lookup(MOV_DST, args[0].lower())
        s = args[1].replace(" ", "").lower()
        mop = 0
        if s.startswith("~") or s.startswith("!"):
            mop, s = 1, s[1:]
        elif s.startswith("::"):
            mop, s = 2, s[2:]
        return word(OPS["mov"], (dst << 19) | (mop << 17) | (lookup(MOV_SRC, s) << 14))
    if mnem == "set":
        count(args, 2)
        return word(OPS["set"], (lookup(SET_DST, args[0].lower()) << 19) | imm(args[1]))
    if mnem in ALU_OPS:
        count(args, 2)
        reg = args[0].lower()
        if reg not in ("x", "y"):
            raise AsmError(f"line {lineno}: ALU operates on x or y")
        return word(OPS["alu"], (ALU_OPS[mnem] << 19) | ((reg == "y") << 18) | imm(args[1]))
    if mnem == "stamp":
        count(args, 0)
        return word(OPS["stamp"], 0)
    if mnem == "crcinit":
        count(args, 0)
        return word(OPS["crcinit"], 0)
    if mnem == "lc":
        count(parts[1:], 1)
        modes = {"off": 0, "on": 1, "flush": 2, "rxoff": 0x10, "rxon": 0x13, "rxclr": 0x12}
        return word(OPS["lc"], lookup(modes, parts[1].lower()))
    if mnem == "evt":
        toks = " ".join(parts[1:]).split()
        count(toks, 2)
        return word(OPS["evt"], (lookup({"set": 1, "clr": 0}, toks[0].lower()) << 21) | ranged(toks[1], 7, "event"))
    raise AsmError(f"line {lineno}: unknown instruction '{mnem}'")


def assemble_file(path, **defines):
    """Assemble a file. A relative path that does not exist is looked up among the
    programs bundled with the SDK (tessera/programs), e.g. "uart/tx.tas"."""
    import os
    if not os.path.exists(path):
        bundled = os.path.join(os.path.dirname(os.path.abspath(__file__)), "programs", path)
        if os.path.exists(bundled):
            path = bundled
    with open(path) as f:
        return assemble(f.read(), defines)


_NAMES = {v: k for k, v in OPS.items()}


def _rev(table):
    return {v: k for k, v in table.items()}


def disassemble(word, sideset=0):
    """One instruction word back to assembly text (labels become numbers)."""
    op = (word >> 27) & 0x1F
    ds = (word >> 22) & 0x1F
    f3 = (word >> 19) & 7
    n = word & 0x1F or 32
    imm = word & 0xFFFF
    dbits = 5 - sideset
    delay = ds & ((1 << dbits) - 1)
    side = ds >> dbits
    name = _NAMES.get(op)
    if name == "jmp":
        cond = _rev(JMP_COND)[f3]
        text = f"jmp {cond + ', ' if cond else ''}{word & 0xFF}"
    elif name == "wait":
        src = _rev(WAIT_SRC).get((word >> 18) & 7, "?")
        text = f"wait {(word >> 21) & 1} {src} {word & 0x1F}"
    elif name == "waitt":
        text = f"waitt {imm}"
    elif name == "in":
        text = f"in {_rev(IN_SRC)[f3]}, {n}"
    elif name == "out":
        text = f"out {_rev(OUT_DST)[f3]}, {n}"
    elif name in ("push", "pull"):
        cond = ("iffull" if name == "push" else "ifempty") if (word >> 21) & 1 else ""
        block = "block" if (word >> 20) & 1 else "noblock"
        text = " ".join(t for t in (name, cond, block) if t)
    elif name == "mov":
        dst, mop, src = _rev(MOV_DST)[f3], (word >> 17) & 3, _rev(MOV_SRC)[(word >> 14) & 7]
        if dst == "x" and src == "x" and mop == 0:
            text = "nop"
        else:
            text = f"mov {dst}, {('', '~', '::', '?')[mop]}{src}"
    elif name == "set":
        text = f"set {_rev(SET_DST)[f3]}, {imm}"
    elif name == "alu":
        text = f"{_rev(ALU_OPS).get(f3, 'alu?')} {'y' if (word >> 18) & 1 else 'x'}, {imm}"
    elif name in ("stamp", "crcinit"):
        text = name
    elif name == "lc":
        text = "lc " + {0: "off", 1: "on", 2: "flush", 3: "flush on", 0x10: "rxoff", 0x13: "rxon",
                        0x12: "rxclr", 0x11: "rxon-noclr"}.get(word & 0x13, f"0x{word & 0x13:x}")
    elif name == "evt":
        text = f"evt {'set' if (word >> 21) & 1 else 'clr'} {word & 7}"
    else:
        text = f".word 0x{word:08x}   ; reserved opcode {op} (no-op)"
    if sideset:
        text += f" side {side}"
    if delay:
        text += f" [{delay}]"
    return text


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(prog="tessera asm", description="Assemble a Tessera program.")
    ap.add_argument("file")
    ap.add_argument("-D", dest="defines", action="append", default=[], metavar="NAME=VALUE",
                    help="constant, like a .define line (repeatable)")
    ap.add_argument("--list", action="store_true", help="also print a disassembly listing")
    ap.add_argument("--hex", action="store_true", help="print only one hex word per line")
    a = ap.parse_args(argv)
    defs = {}
    for d in a.defines:
        k, _, v = d.partition("=")
        try:
            defs[k] = int(v, 0)
        except ValueError:
            ap.error(f"-D {d}: expected NAME=VALUE with a number, like -D BIT=20")
    path = a.file if os.path.exists(a.file) else os.path.join(os.path.dirname(__file__), "programs", a.file)
    if not os.path.isfile(path):
        ap.error(f"{a.file}: no such file, and no bundled program of that name (see 'tessera programs')")
    try:
        words = assemble_file(a.file, **defs)
    except AsmError as e:
        hint = " (set it with -D NAME=VALUE)" if "is not defined" in str(e) else ""
        ap.error(f"{a.file}: {e}{hint}")
    sideset = 0
    with open(path) as f:
        for line in f:
            if line.strip().startswith(".side_set"):
                sideset = int(line.split()[1], 0)
    for i, w in enumerate(words):
        if a.hex:
            print(f"{w:08x}")
        elif a.list:
            print(f"{i:3d}: {w:08x}   {disassemble(w, sideset)}")
        else:
            print(f"{i:3d}: {w:08x}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
