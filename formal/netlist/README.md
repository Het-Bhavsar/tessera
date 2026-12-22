# The chip netlist does what the Verilog says

Tests on the final netlist show that it behaves in the cases they try. This is a proof for all cases: for every
state, every input and every SRAM content, the netlist of the finished layout does the same as the Verilog in
`src/`, clock for clock, from reset on.

```
python3 prove.py tt_um_tessera_het.v                  # the netlist inside CI's tt_submission artifact, 45 s
python3 prove.py tt_um_tessera_het.v --sabotage 100   # change one gate or swap two wires, 100 times
```

| Layout `bd39b2a`, netlist from CI run 51013916622 | |
|---|---|
| Logic cells / flip-flops / SRAMs in the netlist | 97,234 (with fill and buffers) / 4,015 / 3 |
| Points compared for all values | **4,564, all equal** |
| Flip-flops 3 clocks after `rst_n` goes low, from an unknown state | all known, all as in the Verilog |
| Netlists with one change | 100 of 100 refused |

## How

1. Every flip-flop kept its Verilog name through the layout, so the two designs can be cut at the flip-flops. What
   is left between two clocks is plain logic, and a SAT solver (ABC) compares it for all values: the next value of
   every flip-flop, every output pin, every SRAM input.
2. Synthesis merged flip-flops that are always equal. The script guesses the pairs from random simulation, then
   proves each one with the rest. Some are less obvious: bit 31 of the shift mask is always bit 5 of the length.
3. The Verilog promises synthesis that at most one decoded-instruction flag is set (`parallel_case`). The netlist uses
   that promise: without it the proof fails. So the promise is proven as well, for every instruction word.
4. Reset is checked on its own, starting from flip-flops with unknown values, as they are at power-up.

## What it does not show

- Timing, voltage or anything analog. Timing is the static timing report's job.
- That the layout matches the netlist: that is the LVS check in the same CI run.
- That the Verilog is right. That is what the tests, the reference model and the proofs in [`formal/`](../) are for.
- A misreading of the Verilog by Yosys itself, because the layout flow uses Yosys too. The same tests pass on
  the netlist and, in Icarus and Verilator, on the Verilog, which covers part of that.
- The SRAM blocks are taken as they are: the same block with the same inputs gives the same output.

`cells.json` holds the logic function of each standard cell, taken from the liberty file of the IHP Open PDK
(`--cells` writes it again).
