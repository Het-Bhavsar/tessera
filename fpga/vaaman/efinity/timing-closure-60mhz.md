# Vaaman (Trion T120F324, C3): 60 MHz closes in Efinity, 21 Dec 2026

Evidence level: FPGA place and route (static timing from Efinity). The seed 4 bitstream also runs on the
board ([bring-up](../bringup/reports/2026-12-21-60mhz.md), [demos](../capture/reports/2026-12-21-60mhz/capture_report.md)).
RTL: commit 3cababf (branch `fpga/60mhz-pin-path`). Tools: Efinity 2026.2.305.1.7 on Windows 11.
Project settings and constraints unchanged: P&R `TIMING_3`, placer effort 5, one 16.667 ns clock.
Previous report: [timing-closure-2026-12-21.md](timing-closure-2026-12-21.md) (main c773eff).

**60 MHz passes on all ten seeds (0-9): setup slack +0.826 to +1.469 ns, hold +0.306 ns or better.**
The cocotb and lockstep tests pass on this commit in both forms (see "Equivalence").

## Results per seed

"Before" is 27a0590, whose `src/` equals main dd2fca0, the parent of this change.

| Seed | Fmax before | Setup before | Fmax after | Setup after | Hold after |
|---|---|---|---|---|---|
| 0 | 56.430 MHz | −1.054 ns | 64.721 MHz | +1.216 ns | +0.307 ns |
| 1 (project default) | 53.588 MHz | −1.994 ns | 63.984 MHz | +1.038 ns | +0.306 ns |
| 2 | 57.251 MHz | −0.800 ns | 64.338 MHz | +1.124 ns | +0.307 ns |
| 3 | 56.622 MHz | −0.994 ns | 63.127 MHz | +0.826 ns | +0.307 ns |
| 4 | 57.660 MHz | −0.676 ns | 65.660 MHz | +1.437 ns | +0.307 ns |
| 5 | 57.445 MHz | −0.741 ns | 65.176 MHz | +1.324 ns | +0.307 ns |
| 6 | 54.389 MHz | −1.719 ns | 65.244 MHz | +1.340 ns | +0.307 ns |
| 7 | 57.078 MHz | −0.853 ns | 65.321 MHz | +1.358 ns | +0.307 ns |
| 8 | 55.457 MHz | −1.365 ns | 65.798 MHz | +1.469 ns | +0.307 ns |
| 9 | 55.319 MHz | −1.410 ns | 64.466 MHz | +1.155 ns | +0.306 ns |

Logic elements: 24,489 / 112,128 (21.84 %), up from 18,130 (16.17 %). Block RAMs: 6, unchanged.

The ten seeds are not one sweep: a `--nJobs 5` sweep was stopped when the laptop ran low on memory.
Seed 1 is the project compile; the others ran `sweep_seeds --start_seed N --num_seeds 1`, at most three
at a time, on the same synthesized netlist. Seed 2 ran twice and gave the same slacks.

## What limited 60 MHz

`report_timing -npaths 1500 -nworst 1` (the `sta_tclsh` flow) on the old routed results of seeds 1, 2,
4, 5 and 7 gives the worst path into each register. Failing endpoints: 76, 53, 54, 63 and 115, of which
64, 37, 47, 57 and 56 were `pout` or `poe`. The worst paths ran through two shifters in series
(for example `pins_in >> IN_BASE`, source mux, MOV operation, `<< OUT_BASE`), then the mask, the merge
and `commit`. The other failing endpoints had less negative slack: program memory address, `x`, and
line coder, decoder and CRC registers.

## The change (only under `TESSERA_FPGA`)

- `src/engine.v`: each pin data source (OUT, MOV from registers, from pins, from the CRC, SET) has its
  own shifter. `commit` drives only the last select into `pout`, and the enable of `poe`.
- Shift amounts (one-hot) and pin masks are flops written on the same edge as PINCFG, CRCCFG or the
  instruction register, so they are right in every cycle the originals are. `src/tt_um_tessera_het.v`
  passes the next value of the two configuration registers to the engine.
- `src/crc_unit.v`: the width mask and the reflect shift amount are such flops too.
- `syn_preserve` on each engine's `ui_s2` / `uio_s2`: Efinity had merged the copies across engines.

No register visible to the ISA changes in any cycle; no pipeline stage was added.
In seeds 2, 4 and 5 no path group stands out any more: the worst endpoints are spread over the program
memory address, `t_early`, `pout`, the CRC and the line coder.

## Equivalence

- ASIC build: with `TESSERA_FPGA` undefined, every file in `src/` is token-identical to dd2fca0 after
  preprocessing (also with `TESSERA_FLOP_IMEM`, and with `FORMAL`).
- FPGA form against ASIC form: a one-step induction proof with Yosys' SAT solver (YoWASP build) on
  `engine.v` and `crc_unit.v` passes, 79 of 79 goals: every engine register, output and submodule
  input. Three planted bugs (side-set priority, late TX FIFO select, CRC reflect amount) are each caught.
- The proof cuts out the engine's submodules, which are unchanged except `crc_unit` (proved separately),
  and assumes `cfg_pin_d` / `cfg_crc_d` are the next register values. That wiring in the top level is
  covered by the RTL tests below.
- RTL tests, run on a Mac (Icarus 13, cocotb 2.1.0): on 3cababf 45 of 45 in the FPGA form and 45 of 45 in the
  ASIC form; lockstep against the golden model on 200 random programs (four seeds) in the FPGA form and 30 in the
  ASIC form, 0 mismatches. After merging main: 57 of 57 in each form. Verilator 5.054 `--lint-only -Wall`: no
  warnings in either form.

## Commands

In `fpga/vaaman/efinity`, after `call C:\Efinity\2026.2\bin\setup.bat`:

```
python gen_interface.py
efx_run.bat tessera_vaaman.xml --flow compile
efx_run_pnr_sweep.bat tessera_vaaman.xml --nJobs 3 sweep_seeds
efx_run.bat --flow sta_tclsh --tcl_script report.tcl tessera_vaaman.xml    # many paths, not one
```
