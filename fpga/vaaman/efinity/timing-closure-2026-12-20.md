# Vaaman (Trion T120F324, C3): Efinity timing at 60 MHz, 20 Dec 2026

Evidence level: FPGA place and route (static timing from Efinity). Not run on a board.
Tools: Efinity 2026.2.305.1.7 on Windows. Constraint: `tessera_vaaman.sdc`, one clock of
16.667 ns (PLL_BR2, VCO 960 MHz, output 60.000 MHz per `outflow/tessera_vaaman.pt.rpt`).

## Baseline on current main (2f36246, "Registered reset")

Commands, in `fpga/vaaman/efinity`, after `call C:\Efinity\2026.2\bin\setup.bat`:

```
python gen_interface.py
efx_run.bat tessera_vaaman.xml --flow compile
```

All four stages pass (map, interface, pnr, pgm); timing fails at 60 MHz.

| Item | Value | Report |
|---|---|---|
| Setup slack | −2.617 ns | `tessera_vaaman.timing.rpt` |
| Hold slack | +0.307 ns | `tessera_vaaman.timing.rpt` |
| Fmax | 51.856 MHz (19.284 ns) | `tessera_vaaman.timing.rpt` |
| Worst setup path | `u_tessera/eng[0].u_engine/ir_oh[3]` → `u_tessera/eng[0].u_engine/x_ne_y`, 13 logic levels, 18.609 ns | `tessera_vaaman.timing.rpt` |
| Logic elements | 20,094 / 112,128 (17.92 %) | `tessera_vaaman.place.rpt` |
| Block RAMs | 6 / 1,056 (0.57 %) | `tessera_vaaman.place.rpt` |
| Multipliers | 0 / 320 | `tessera_vaaman.place.rpt` |

Synthesis warning EFX-0657 (three times): each engine's RX FIFO memory
(`eng[n].u_engine/u_rxf/mem`, 512 bits, `src/fifo.v:28`) is mapped into logic because it
failed RAM decomposition.

## Earlier-RTL runs (630b9e2, before the registered reset), all at the 60 MHz constraint (16.667 ns)

These runs are on the earlier RTL 630b9e2, not on current main. Numbers were copied from the
Efinity reports of each run.

| Run | Settings changed | Fmax (MHz) | Setup slack (ns) | Hold (ns) | LEs | Worst path (levels) |
|---|---|---|---|---|---|---|
| baseline | none | 50.546 | -3.117 | +0.306 | 19,740 | cfg_ccfg[2] -> eng[2] y_zero (15) |
| retiming=2 | synthesis retiming 2 | 50.546 | -3.117 | +0.306 | 19,740 | same as baseline |
| retiming=2 + carry-skip | + insert-carry-skip 1 | 50.546 | -3.117 | +0.306 | 19,740 | same as baseline |
| placer effort 5 | placer_effort_level 5 (not confirmed to reach efx_pnr) | 50.987 | -2.946 | +0.306 | 19,740 | eng[0] osr_cnt -> x_ne_y (15) |
| retiming=2 + fanout 32 | + fanout-limit 32 | 51.645 | -2.696 | +0.306 | 20,217 | eng[1] x -> x_ne_y (14) |
| CONGESTION_1 | P&R optimization_level | 47.203 | -4.518 | +0.306 | 19,740 | cfg_shift[1] -> eng[1] y_zero (14) |
| CONGESTION_2 | P&R optimization_level | 49.801 | -3.413 | +0.306 | 19,740 | eng[0] ir_oh -> x_ne_y (14) |
| CONGESTION_3 | P&R optimization_level | 48.333 | -4.023 | +0.306 | 19,740 | eng[0] uio_s2 -> eng[2] x_ne_y (15) |
| TIMING_1 | P&R optimization_level | 50.651 | -3.076 | +0.306 | 19,740 | eng[2] tx_count -> x_ne_y (15) |
| TIMING_2 | P&R optimization_level | 53.316 | -2.089 | +0.306 | 19,740 | cfg_pin[0] -> eng[0] x_ne_y (14) |
| TIMING_3 | P&R optimization_level | 52.829 | -2.262 | +0.306 | 19,740 | eng[0] uio_s2 -> eng[1] pout (15) |
| TIMING_2 + retiming 2 + fanout 32 | combined | 51.924 | -2.592 | +0.306 | 20,217 | cfg_shift[0] -> eng[0] x_zero (14) |

## 48 MHz finding (earlier RTL 630b9e2; finding only, the project stays at 60 MHz)

PLL 10 MHz × 96 / 20 = 48.000 MHz, constraint 20.833 ns:

- retiming 2 + fanout 32, default P&R: setup +0.272 ns, hold +0.307 ns, Fmax 48.636 MHz, 20,217 LEs.
- default synthesis, P&R TIMING_2: setup +1.529 ns, hold +0.307 ns, Fmax 51.803 MHz, 19,740 LEs,
  worst path eng[2] osr_cnt -> x_zero (14).

Nothing in the repository was switched to 48 MHz.

## Bring-up facts that depend on the chip clock

- `fpga/vaaman/bringup/smoke.py` checks the chip clock at 60 MHz ±1 % (`abs(mhz - 60) < 0.6`)
  and creates the device without passing `clock_hz` to the SDK.
- The host SPI limit is SCK ≤ clk/8 (`docs/isa.md`); at a chip clock below 60 MHz it drops
  below 7.5 MHz.

## Excluded

A seed sweep whose clock constraint changed while it was running. Its results are not
comparable with the runs above and are not reported.
