# Plan and review (15 Dec 2026)

*Historical: the plan as written on 15 Dec. Where it differs from the [README](../README.md) or the
[write-up](writeup.md), those are current (for example: 3 engines, SRAM program memory, host SPI v2).*

Deadline 18 Jan 2027 11:59 pm AoE (19 Jan 5:29 pm IST). Team target: submit 17 Jan.
About 33 days. Team: Het (RTL, timing), Krupal (FPGA bench, host firmware, hardware), AI agents under review.

## 1. Verdict on the original plan

**Keep:** the core idea (several engines, absolute-time I/O, programmable line coding and CRC), Vaaman as
stand-in silicon, Pico 2 as host, blind test, a market-data closing demo.

**Change:**

| Original | Problem | Change to |
|---|---|---|
| OCaml / Hardcaml | Team is new to it; costs a week of learning inside a 5-week window | Verilog-2005 for all RTL. Hardcaml only if someone already knows it |
| Long protocol list up front | Judges score reprogrammability and evidence, not list length | 3 tiers (below); a protocol counts only with an evidence level |
| ITCH "117–140 ns" latency target | Unverified number; no CMOS5L silicon exists; pad timing is an estimate | Show *cycle counts* from timebase stamps; never quote ns we cannot measure |
| "How we beat Escapement" | Strongest public rival is actually Wirelingo (3 PIO-style cores, fixed line-code menu) | Differentiator: line coding is a **table**, so new codings need no RTL change |
| Freeze on 14 Jan | No room for GDS reruns, GL sim or a blind test | Feature freeze 7 Jan, tagged RTL freeze 10 Jan |
| GPS for timestamps | Adds cost and work; not needed for the demo | Dropped. Timebase cycle stamps only |

## 2. Why 60 MHz matters (do the arithmetic, not hope)

| Protocol | Bit/half-bit time | Clocks at 60 MHz | Clocks at 50 MHz |
|---|---|---|---|
| USB full speed (12 Mb/s) | 83.3 ns | 5 | 4.17 (not integer) |
| 10BASE-T Manchester half-bit | 50 ns | 3 | 2.5 (not integer) |
| USB low speed (1.5 Mb/s) | 667 ns | 40 | 33.3 |
| UART 115200 | 8.68 µs | 520.8 | 434 |

USB FS and 10BASE-T need 60 MHz (or a fractional/dual-edge baud generator). If 60 MHz will not close,
we fall back to 50 MHz and demote those two to "model + RTL only". Clock accuracy also matters:
10BASE-T allows ±100 ppm and the demo-board clock measured +92 ppm on one unit — inside, but barely.

## 3. Protocol tiers

- **Tier 1 (must, FPGA-proven):** UART, SPI (host and device), I2C (open drain, clock stretching),
  all three running at once on separate engines.
- **Tier 2 (should):** USB LS/FS (NRZI + bit stuffing + CRC5/16), 10BASE-T TX (Manchester), CAN
  (bit stuffing + CRC15 + arbitration via drive-vs-sense), DMX512, WS2812.
- **Tier 3 (could):** I2S → S/PDIF (biphase-mark), DALI (Manchester, slow), 1-Wire, ITCH filter demo.
- **Reprogrammability proof:** a new line coding added as a table only; the blind test after the RTL tag.

## 4. Risk register

| # | Risk | Likelihood | Impact | Mitigation | Owner |
|---|---|---|---|---|---|
| 1 | Verilog learning curve | High | High | Small modules, lint clean, AI writes tests not RTL logic | Het |
| 2 | 4× SRAM macro physical design fails (power, LVS) | Med | High | Harden **one** SRAM in CI in week 1, then four; fallback flop-based 64×32 memories | Het |
| 3 | 60 MHz timing fails | Med | Med | Register every block boundary; check timing every CI run; 50 MHz fallback | Het |
| 4 | Area over budget | Med | Med | Cut list (below); parameters for engines/FIFO/depth | Het |
| 5 | Verification thin | High | High | Golden model from day 1; every feature lands with tests | Both |
| 6 | 10BASE-T RX analog front end | Med | Low | RX needs an external comparator; TX-only demo is acceptable | Krupal |
| 7 | FPGA ≠ ASIC behaviour | Med | Med | Same RTL; only a thin wrapper in fpga/; GL sim on ASIC netlist | Krupal |
| 8 | Write-up left to the end | High | High | Docs written alongside code; write-up draft by 10 Jan | Both |
| 9 | Schedule slip | High | High | Weekly gate: if a milestone misses, cut scope, never the freeze date | Both |

## 4b. Area finding (15 Dec, measured with Yosys + IHP cells)

The 8x4 die is 1.225 mm². With 32-word flip-flop program memory the design was 0.93 mm² of cells, which
does not fit. After area work: 0.70 mm² with 16-word flop memory (default build, fits on paper),
~0.53 mm² + 0.20 mm² of SRAM with 256-word IHP SRAM. **The SRAM is what makes real programs fit;
getting one macro through the flow is now the week-1 critical path.** Fallback stays the 16-word build.

## 4c. Layout finding (15 Dec, local LibreLane run, same versions as CI)

- DELAY 4 synthesis: 1.02 mm² of cells, does not fit with 4 SRAMs. AREA 0: 0.56 mm² (chosen).
- All 4 SRAMs placed and powered (ExtendPowerStripes: 17-19 stripe pairs each).
- After placement + CTS: typical-corner setup slack +2.01 ns at 60 MHz.
- **Global routing is congested: Metal3 112%, Metal2 95% (CMOS5L tiles route on Metal1-4 only).**
  **Cuts made (15 Dec, night):** pin groups no longer wrap (rotators → shifters), IN/OUT/ALU share two
  shifters instead of six (engine 105k → 98k µm²), and the 4th engine + its SRAM were dropped (cut list).
  Engine count stays a parameter: if CI shows margin, 4 can be tried again.
- Why Metal3: tiles route on Metal2 (vertical), Metal3 (horizontal), Metal4 (vertical, also carries
  the power stripes). The die is wide and short, so long horizontal buses between engines pile onto
  the one horizontal layer while Metal4 sits at ~35%. 16 Dec: read-back muxes and timebase made local
  to each engine to remove those buses.

| Run (15-16 Dec) | Metal3 after global route | Total overflow | Detailed route, pass 0 → 1 → 2 |
|---|---|---|---|
| 4 engines, density 65 | 112.5% | ~41,800 | 40,984 → (stopped) |
| 3 engines, density 65 | 78.7% | ~3,900 | 40,984 → ~25,000 (stopped) |
| 3 engines, density 52 | 83.0% | ~4,600 | (stopped: worse global route) |
| 3 engines, local read-back + timebase, density 65 | 74.2% | ~1,400 | 35,377 → 19,327 → 17,798 → … → **93** after 64 passes |
| + Metal4 keep-out over SRAM bodies | 74.2% | ~1,400 | 35,558 → … → 15 → re-route after diodes → **20**, all on the same net |
| + Metal2-4 keep-outs over SRAM bodies | 74.2% | ~1,400 | (stopped: same global route) |
| + OR-chained read-back and pin buses | **73.7%** | **33** (Metal2/4: 0) | 30,461 → … → **0**; antenna re-route 0 |
| + post-route repair (`wokwi_r2`, single-cycle fetch) | same | same | 307 → 52 → 42 → **0**; LVS clean; precheck clean; 73 MHz typ / 45 MHz slow |
| IR pipeline + timing fixes (`w60f`, 17 Dec) | 70.1% | 63 | **0**; LVS clean; **60 MHz at every corner: 62.9 MHz slow / 98 MHz typ** |

The 93 residual violations (16 Dec) were all one net crossing the centre SRAM on Metal3/Metal4
(shorts with the macro and its power stripes): the global router planned a path over the macro that
the detailed router could not build. First fix: `ROUTING_OBSTRUCTIONS` on Metal4 over each SRAM body (93 → 15-20, still the same net).
Second fix: keep-outs on Metal2-4, stopping 1 µm short of the macro pin edge.

## 5. Cut order (if area or timing fails)

trace buffer → dual-edge sampling → indexed FIFO access → 4th engine → byte-compare instruction.
**Never cut:** line coder, CRC, timebase. These are the differentiator.

## 6. Weekly milestones

| Week | Dates | Gate (all must be true) |
|---|---|---|
| 1 | 15–21 Dec | ~~ISA v0 frozen~~ (done 15 Dec) · ~~engines, line coder, CRC in RTL~~ (done, 13 tests) · repo on GitHub with **gds + test CI green** on the 16-word build · one SRAM hardened in CI · golden model runs UART TX |
| 2 | 22–28 Dec | ~~golden-model lockstep, I2C, CAN arbitration, receiver~~ (done 15 Dec) · **routing closed (cuts if needed)** · GDS + precheck green in CI · Vaaman bring-up with Pico 2 host |
| 3 | 29 Dec–4 Jan | DPLL + RX decode/destuff; USB LS/FS and 10BASE-T on FPGA; CAN arbitration; 60 MHz timing met or fallback decided |
| 4 | 5–11 Jan | **7 Jan feature freeze**; GL sim of all tests; FPGA demos recorded; **10 Jan RTL tag**; blind test runs |
| 5 | 12–17 Jan | Write-up, video, AI-use doc, final precheck; **submit 17 Jan** |

## 7. Submission checklist (from the competition rules)

- [ ] Public repo with RTL and tests
- [ ] GDS action and precheck passing
- [ ] Architecture and ISA documentation
- [ ] Assembler/toolchain with example programs
- [ ] Verification write-up (gate-level sim strongly recommended; video optional)
- [ ] Description of how AI tools were used
- [ ] Sign-up form submitted, team names correct
