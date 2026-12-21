# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Checks on the parts of the SDK a user touches first: the command line, the README's own
code, the examples, the assembler's error messages and the host API's error paths."""

import glob
import os
import random
import re
import runpy

import pytest

from tessera import AsmError, Tessera, TesseraError, __version__, assemble, disassemble
from tessera import cli
from tessera.regs import sidecfg, uo
from tessera.sim import Recorder
from tessera.transport import SerialTransport

HERE = os.path.dirname(__file__)
SDK = os.path.join(HERE, "..")


def run(capsys, *argv):
    """Run the command line; return (exit code, stdout, stderr)."""
    try:
        code = cli.main(list(argv))
    except SystemExit as e:                       # argparse errors and our own one-line errors
        code = e.code
        if isinstance(code, str):                 # SystemExit("message") prints it and exits 1
            print(code, file=__import__("sys").stderr)
            code = 1
    out = capsys.readouterr()
    return code, out.out, out.err


# ---------------------------------------------------------------- command line
def test_cli_version(capsys):
    code, out, _ = run(capsys, "--version")
    assert code == 0 and out.strip() == f"tessera-sdk {__version__}"


def test_cli_programs_lists_every_bundled_program(capsys):
    code, out, _ = run(capsys, "programs")
    names = [line.split()[0] for line in out.splitlines()]
    on_disk = sorted(os.path.relpath(p, os.path.join(SDK, "tessera", "programs")).replace(os.sep, "/")
                     for p in glob.glob(os.path.join(SDK, "tessera", "programs", "*", "*.tas")))
    assert code == 0 and names == on_disk and len(names) >= 25


def test_cli_asm_forms(capsys):
    code, out, _ = run(capsys, "asm", "uart/tx.tas", "-D", "BIT=20")
    plain = [line.split(":")[1].strip() for line in out.splitlines()]
    code2, out2, _ = run(capsys, "asm", "uart/tx.tas", "-D", "BIT=20", "--hex")
    code3, out3, _ = run(capsys, "asm", "uart/tx.tas", "-D", "BIT=20", "--list")
    assert code == code2 == code3 == 0
    assert plain == out2.split() and len(plain) == 13
    assert "waitt 20" in out3 and all(w in out3 for w in plain)


@pytest.mark.parametrize("argv, expect", [
    (["asm", "nope.tas"], "no such file"),
    (["asm", "uart/tx.tas"], "-D NAME=VALUE"),                # BIT not given
    (["asm", "uart/tx.tas", "-D", "BIT"], "expected NAME=VALUE"),
    (["asm", "uart/tx.tas", "-D", "BIT=fast"], "expected NAME=VALUE"),
    (["bogus"], "invalid choice"),
    (["demo", "modbus"], "invalid choice"),
])
def test_cli_errors_are_one_line_not_a_traceback(capsys, argv, expect):
    code, out, err = run(capsys, *argv)
    assert code == 2 and expect in err and "Traceback" not in err and out == ""


def test_cli_asm_reports_the_line_of_a_bad_instruction(capsys, tmp_path):
    f = tmp_path / "bad.tas"
    f.write_text("nop\nnop\njmp 300\n")
    code, _, err = run(capsys, "asm", str(f))
    assert code == 2 and "line 3" in err and "300" in err


def test_cli_info(capsys):
    code, out, _ = run(capsys, "info")
    fields = dict(line.split(None, 1) for line in out.splitlines())
    assert code == 0 and fields["id"] == "TES1" and fields["engines"] == "3" and fields["version"] == "5"


def test_cli_info_without_a_port_that_exists(capsys):
    code, _, err = run(capsys, "info", "--port", "/dev/tessera-not-here")
    assert code == 1 and "Traceback" not in err and ("pyserial" in err or "cannot open" in err)


@pytest.mark.parametrize("argv, expect", [
    (["demo", "uart", "--text", "hi"], "b'hi'"),
    (["demo", "uart", "--baud", "115200"], "b'hello'"),
    (["demo", "spi", "--mode", "0"], "looped back b'hello'"),
    (["demo", "spi", "--mode", "3"], "MOSI decoded b'hello'"),
    (["demo", "i2c", "--hz", "100000"], "ACKs (True, True)"),
])
def test_cli_demos(capsys, argv, expect):
    code, out, _ = run(capsys, *argv)
    assert code == 0 and expect in out


def test_cli_demo_crc_presets_all_match(capsys):
    code, out, _ = run(capsys, "demo", "crc")
    lines = out.splitlines()
    assert code == 0 and len(lines) >= 6 and all(line.endswith("ok") for line in lines)


def test_cli_demo_writes_a_waveform(capsys, tmp_path):
    vcd = tmp_path / "uart.vcd"
    code, out, _ = run(capsys, "demo", "uart", "--vcd", str(vcd))
    text = vcd.read_text()
    assert code == 0 and str(vcd) in out
    assert "$var wire 1 ! tx $end" in text and text.count("\n#") >= 10      # one line per edge


# ---------------------------------------------------------------- README and examples
def test_readme_python_runs_as_written(tmp_path, monkeypatch):
    """Every ```python block in sdk/README.md, run in order in one namespace."""
    blocks = re.findall(r"```python\n(.*?)```", open(os.path.join(SDK, "README.md")).read(), flags=re.S)
    assert len(blocks) >= 2
    monkeypatch.chdir(tmp_path)                    # the README writes line.vcd
    ns = {}
    for b in blocks:
        exec(compile(b, "sdk/README.md", "exec"), ns)
    line = ns["rec"]["line"]                       # the second block records its own pin
    assert 0 in line and 1 in line and os.path.exists("line.vcd")


def test_readme_shell_commands_exist():
    """Every `tessera ...` line in the README parses as a real command."""
    text = open(os.path.join(SDK, "README.md")).read()
    cmds = re.findall(r"^tessera (\w+)", text, flags=re.M)
    assert cmds and set(cmds) <= {"asm", "programs", "info", "demo"}


@pytest.mark.parametrize("path", sorted(glob.glob(os.path.join(SDK, "examples", "*.py"))))
def test_examples_run(path, capsys, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)                    # uart_hello.py writes a waveform file
    monkeypatch.setattr("sys.argv", [path])        # no serial port: the simulated chip
    runpy.run_path(path, run_name="__main__")
    assert capsys.readouterr().out.strip()


# ---------------------------------------------------------------- assembler
BAD_LINES = [
    "jmp", "in x", "in x,", "out pins", "lc", "lc bogus", "evt", "evt set", "evt toggle 1", "wait",
    "wait 1", "set x", "set", "mov x", "mov", "add x", "waitt", ".define", ".define X", ".side_set",
    ".side_set x", ".side_set 5", "push bogus", "pull nonsense", "nop extra", "stamp 3",
    "jmp 300", "jmp -1", "jmp nowhere", "wait 2 gpio 1", "wait 1 gpio 40", "evt set 9",
    "in x, 0", "out pins, 33", "set x, 70000", "waitt 65536", "mov q, x", "mov x, ~~y",
    "add z, 1", "crcinit [40]", "nop side 1", ".side_set 2\nnop", ".side_set 1\nnop side 2",
    "in  ,  ", "[3]", "side 1", "frobnicate x",
]


@pytest.mark.parametrize("src", BAD_LINES)
def test_assembler_rejects_bad_lines_with_a_line_number(src):
    with pytest.raises(AsmError, match=r"^line \d+: "):
        assemble("nop\n" + src)                   # so the bad line is line 2 (or 3)


def test_assembler_never_fails_any_other_way():
    """Random token soup: the only allowed outcomes are a program or an AsmError."""
    rng = random.Random(7)
    toks = ["jmp", "wait", "waitt", "in", "out", "push", "pull", "mov", "set", "add", "shl", "lc",
            "evt", "nop", "stamp", "crcinit", "x", "y", "pins", "isr", "osr", "pc", "line", "now",
            "gpio", "evt", "!x", "x--", ",", "1", "0", "33", "255", "256", "-1", "0x1ffff", "side",
            "[2]", "[99]", ":", "a:", ".define", ".side_set", "~x", "::y", "block", "iffull", ";"]
    for _ in range(3000):
        src = "\n".join(" ".join(rng.choice(toks) for _ in range(rng.randint(1, 5)))
                        for _ in range(rng.randint(1, 4)))
        try:
            for w in assemble(src):
                assert 0 <= w < 1 << 32
        except AsmError as e:
            assert str(e).startswith("line ")


def test_disassembler_takes_any_word_and_round_trips_what_the_assembler_makes():
    rng = random.Random(11)
    for _ in range(20000):
        w, ss = rng.getrandbits(32), rng.choice([0, 0, 1, 2, 4])
        text = disassemble(w, ss)
        assert isinstance(text, str) and text
    prog = "top: set x, 5\nloop: out pins, 1 [3]\njmp x--, loop\nwait 1 gpio 24\npush noblock\njmp top"
    words = assemble(prog)
    assert assemble("\n".join(disassemble(w) for w in words)) == words


# ---------------------------------------------------------------- host API
def test_program_that_does_not_fit_is_refused():
    dev = Tessera()
    dev.load(0, [0] * 256)
    with pytest.raises(TesseraError, match="257 words"):
        dev.load(0, [0] * 257)


def test_unknown_register_and_missing_chip():
    dev = Tessera()
    with pytest.raises(TesseraError, match="unknown engine register"):
        dev.configure(0, baud=9600)

    class Nothing:                                 # a link with no chip on the other end
        clock_hz = 60_000_000

        def read(self, addr):
            return 0

    with pytest.raises(TesseraError, match="no Tessera found"):
        Tessera(Nothing()).info()


def test_fifo_errors_say_which_engine():
    dev = Tessera()                                # engine 1 is stopped: nothing drains its FIFO
    dev.push(1, 1)
    dev.push(1, 2)
    with pytest.raises(TesseraError, match="engine 1: TX FIFO stayed full"):
        dev.push(1, 3, tries=3)
    with pytest.raises(TesseraError, match="engine 2: only 0 of 2 words"):
        dev.drain(2, 2, tries=5)


def test_gpio_and_engine_registers():
    dev = Tessera()
    dev.gpio(out=1 << uo(4), oe=1 << uo(4))        # host drives one pin directly
    dev.wait(4)
    assert dev.model.pin(uo(4)) == 1
    dev.load(0, "set x, 0x1234\nloop: jmp loop\n")
    dev.start(1)
    dev.wait(8)
    assert dev.x(0) == 0x1234 and dev.status(0)["tx_count"] == 0
    dev.stop(1)
    assert dev.enabled == 0


def test_recorder_vcd_has_one_timestamp_per_change(tmp_path):
    dev = Tessera()
    rec = Recorder(dev.model, {"p": uo(2)})
    dev.load(0, ".side_set 1\nloop: nop side 1 [7]\nnop side 0 [7]\njmp loop side 0\n")
    dev.configure(0, side=sidecfg(base=uo(2), bits=1), mask=1 << uo(2))
    dev.start(1)
    dev.wait(200)
    rec.stop()
    n = len(rec["p"])
    dev.wait(50)
    assert len(rec["p"]) == n                      # stop() really stops recording
    edges = sum(a != b for a, b in zip(rec["p"], rec["p"][1:]))
    path = tmp_path / "p.vcd"
    rec.write_vcd(str(path))
    stamps = re.findall(r"^#(\d+)$", path.read_text(), flags=re.M)
    assert edges >= 10 and len(stamps) == edges + 1
    assert [int(s) for s in stamps] == sorted(int(s) for s in stamps)


# ---------------------------------------------------------------- serial bridge protocol
class FakePort:
    """Stands in for pyserial: records what the SDK sends, answers from a script."""

    def __init__(self, answers):
        self.sent, self.answers, self.closed = [], list(answers), False

    def write(self, data):
        self.sent.append(data.decode().strip())

    def readline(self):
        return (self.answers.pop(0) + "\n").encode() if self.answers else b""

    def close(self):
        self.closed = True


def test_serial_transport_line_protocol():
    port = FakePort(["0000abcd", "K", "K", "K", "00000001 00000002", "00393870", "K"])
    t = SerialTransport(None, ser=port)
    assert t.read(0x105) == 0xABCD                 # address is 7 bits
    t.write(0x07, 0x1_0000_0101)                   # value is 32 bits
    t.burst(0x05, [1, 2])
    t.push_words(1, [0xDEADBEEF])
    assert t.drain_words(2, 2, tries=16) == [1, 2]
    assert t.set_spi_hz(3_750_000) == 0x393870
    t.set_quad(True)
    t.close()
    assert port.sent == ["R 05", "W 07 00000101", "B 05 2 00000001 00000002", "P 1 1 deadbeef",
                         "D 2 2 10", "S 393870", "Q 1"]
    assert port.closed


def test_serial_transport_errors():
    with pytest.raises(IOError, match="timeout"):
        SerialTransport(None, ser=FakePort([])).read(0)
    with pytest.raises(IOError, match="E bad address"):
        SerialTransport(None, ser=FakePort(["E bad address"])).write(0, 0)
    dev = Tessera(SerialTransport(None, ser=FakePort(["E 0 of 4"])))
    with pytest.raises(TesseraError, match="engine 0"):
        dev.drain(0, 4)
