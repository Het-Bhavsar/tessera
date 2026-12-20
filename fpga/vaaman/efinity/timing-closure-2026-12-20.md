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

## P&R optimization levels on current main (2f36246), 60 MHz constraint (16.667 ns)

Same synthesis result as the baseline; only the place-and-route `optimization_level` changes.
Command, in `fpga/vaaman/efinity` after the baseline compile:

```
efx_run_pnr_sweep.bat tessera_vaaman.xml --nJobs 3 sweep_opt_levels
```

Numbers copied from each level's `run_sweep_*/<level>/outflow/tessera_vaaman.timing.rpt`
and `.place.rpt`. Logic elements are 20,094 (17.92 %) in every run.

| P&R optimization level | Fmax (MHz) | Setup slack (ns) | Hold slack (ns) | Worst setup path (logic levels) |
|---|---|---|---|---|
| default (baseline) | 51.856 | −2.617 | +0.307 | eng[0] `ir_oh[3]` → eng[0] `x_ne_y` (13) |
| CONGESTION_1 | 48.584 | −3.916 | +0.306 | `cfg_shift[2][13]` → eng[2] `y_zero` (13) |
| CONGESTION_2 | 50.030 | −3.321 | +0.306 | `cfg_shift[2][13]` → eng[2] `x_ne_y` (14) |
| CONGESTION_3 | 46.867 | −4.670 | +0.306 | `cfg_shift[2][11]` → eng[2] `x_ne_y` (14) |
| TIMING_1 | 51.634 | −2.700 | +0.306 | eng[0] `u_crc/crc[7]` → eng[0] `x_ne_y` (14) |
| TIMING_2 | 52.896 | −2.238 | +0.307 | eng[0] `uio_s2[0]` → eng[0] `x_ne_y` (14) |
| TIMING_3 | 53.079 | −2.173 | +0.307 | eng[1] `ir[19]` → eng[1] `x_ne_y` (14) |

No level meets 60 MHz. The project files are unchanged (default optimization level).

## Bring-up facts that depend on the chip clock

- `fpga/vaaman/bringup/smoke.py` checks the chip clock at 60 MHz ±1 % (`abs(mhz - 60) < 0.6`)
  and creates the device without passing `clock_hz` to the SDK.
- The host SPI limit is SCK ≤ clk/8 (`docs/isa.md`); at a chip clock below 60 MHz it drops
  below 7.5 MHz.
