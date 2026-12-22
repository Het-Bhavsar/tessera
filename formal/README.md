# Formal proofs (SymbiYosys)

Properties live in the RTL under `ifdef FORMAL`; each harness here holds configuration constant
(`anyconst`) and leaves every other input free, so a PASS is a proof for all input sequences.

```sh
cd formal && sby -f fifo.sby && sby -f crc_unit.sby && sby -f linecoder.sby && sby -f linedec.sby && sby -f lineloop.sby
```

Needs SymbiYosys. FIFO and CRC use `smtbmc z3`; the coder and decoder use `abc pdr` (Z3 k-induction ran
out of memory on them).

| Proof | Property | Result |
|---|---|---|
| fifo | count <= depth; full/empty match count; pointer difference = count | PASS (15 Dec 2026) |
| crc_unit | pending bits <= 32 | PASS (15 Dec 2026) |
| linecoder | buffer fill <= 32; bits above fill are zero; USB/HDLC stuffing run counter < N | PASS (16 Dec 2026) |
| linedec | decoded-bit fill <= 32; bits above fill are zero; chip index in range | PASS after fix (16 Dec 2026): the first run found a real bug — `align` with a 1-chip code started the chip index out of range and skipped 3 chips |
| lineloop | Coder wired into decoder, with the table, chips per bit, mode, idle level, alignment and message all free constants. Assumes the table is decodable and the first edge starts chip `align`. Every delivered bit equals the sent bit, no error flag, all bits arrive (unless more than 16 chips pass with no edge). Bounded: 8-bit messages at 2 clocks per chip (`bmc`), 6-bit at 3 (`div3`). `reach` must FAIL: it shows a 4-chip toggle-mode message gets through, so the check is not empty. `abc bmc3` | PASS (21 Dec 2026); without the decodable assumption it fails |

The proof that the finished layout's netlist equals the Verilog is in [`netlist/`](netlist/README.md).
