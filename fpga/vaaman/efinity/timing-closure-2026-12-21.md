# Vaaman (Trion T120F324, C3): Efinity timing at 60 and 48 MHz, 21 Dec 2026

Evidence level: FPGA place and route (static timing from Efinity). Not run on a board.
RTL: main c773eff. Tools: Efinity 2026.2.305.1.7 on Windows 11.
Project settings as committed: P&R `TIMING_3`, placer effort 5, seed 1.
Previous report: [timing-closure-2026-12-20.md](timing-closure-2026-12-20.md) (main 2f36246).

**60 MHz still fails (setup −1.994 ns, Fmax 53.588 MHz). 48 MHz passes (setup +2.403 ns).**

## Commands

In `fpga/vaaman/efinity`, after `call C:\Efinity\2026.2\bin\setup.bat`; each build in its own checkout:

```
python gen_interface.py                 # 60 MHz build
python gen_interface.py --mhz 48        # 48 MHz build
efx_run.bat tessera_vaaman.xml --flow compile
```

All four stages pass (map, interface, pnr, pgm) in both builds.

## Results

| Item | 60 MHz build | 48 MHz build | Report |
|---|---|---|---|
| Clock constraint | 16.667 ns | 20.833 ns | `tessera_vaaman.timing.rpt` |
| PLL output (VCO 960 MHz) | 60.0000 MHz | 48.0000 MHz | `tessera_vaaman.pt.rpt` |
| Setup slack | **−1.994 ns** | **+2.403 ns** | `tessera_vaaman.timing.rpt` |
| Hold slack | +0.307 ns | +0.307 ns | `tessera_vaaman.timing.rpt` |
| Fmax | 53.588 MHz (18.661 ns) | 54.259 MHz (18.430 ns) | `tessera_vaaman.timing.rpt` |
| Worst setup path | `cfg_pin[2][11]` → eng[2] `pout[22]`, 14 logic levels | eng[2] `ir[14]` → eng[2] `pout[12]`, 13 logic levels | `tessera_vaaman.timing.rpt` |
| Logic elements | 18,130 / 112,128 (16.17 %) | same | `tessera_vaaman.place.rpt` |
| Block RAMs | 6 / 1,056 (0.57 %) | same | `tessera_vaaman.place.rpt` |

Synthesis warning EFX-0657: the RX FIFO memories (512 bits on engine 0, 128 bits on engines 1-2) and
the 64-bit FIFO memories (`src/fifo.v:38`) are mapped into logic.

## Compared with 20 Dec (60 MHz constraint)

| RTL, P&R settings | Fmax | Setup slack | Logic elements | Worst path ends at |
|---|---|---|---|---|
| 2f36246, default | 51.856 MHz | −2.617 ns | 20,094 | eng[0] `x_ne_y` |
| 2f36246, TIMING_3 (best of six) | 53.079 MHz | −2.173 ns | 20,094 | eng[1] `x_ne_y` |
| c773eff, TIMING_3 + placer effort 5 | 53.588 MHz | −1.994 ns | 18,130 | eng[2] `pout[22]` |

- The RTL and the placer effort changed together, so this does not separate their effects.
- The worst path no longer ends at a jump flag. In both builds it ends at engine 2's pin output
  register `pout`.
- Each report lists only the single worst setup path, so paths close behind it are not known.
- One seed was run per build.

## Which build to use

- Bring-up: the 48 MHz build, with `smoke.py --port … --mhz 48`. The 60 MHz bitstream fails timing
  and should not be used as hardware evidence.
- At 48 MHz the host SPI limit (SCK ≤ clk/8) is 6 MHz, and 10BASE-T does not work (needs 60 MHz,
  `docs/decisions.md`, 20 Dec).
