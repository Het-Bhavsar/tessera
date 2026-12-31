# Logic-analyzer protocol check, 31 Dec 2026 — the demos of 22 Dec on the board

First hardware run of `capture/demos_more.py`. Everything in it had only ever run on the Python
chip model; **all 13 now have a capture from the board**, decoded by the SDK's device models and
line-code definitions, never by the encoder that made the signal. Eleven passed in the first run;
`mdio_write` and `identify_fm0` followed later the same day, once the pull-up and the jumper they
need were fitted (and, for `identify_fm0`, the demo's own fault was fixed).

Setup: Vaaman V0.3, 60 MHz build `tessera_vaaman_60mhz_isa1_efdfd15_seed0.hex` (ISA v1, VERSION 6,
ID `54455331`). Host: the Windows bench PC "homemate", Pico 2 bridge on COM7, Saleae Logic over
sigrok-cli 0.7.2 / libsigrok 0.5.2 under the `fx2lafw` driver. `bringup/smoke.py --mhz 60` passed
12 of 12 beforehand, measured clock 59.952 MHz. The captures are the `.vcd` files next to this report; open them in PulseView or GTKWave.

## Result

| # | Demo | Evidence | Result | What the capture showed |
|---|---|---|---|---|
| 1 | `line_fm0` | FPGA | **PASS** | Biphase-space (FM0), table 0x1313: 127 chips as the Line Code Atlas defines them, from chip 0 of 127 |
| 2 | `line_miller` | FPGA | **PASS** | Miller (delay code, MFM), table 0x2021: 125 chips, from chip 0 of 124 |
| 3 | `line_biphase_mark` | FPGA | **PASS** | Biphase-mark (FM, FM1), table 0x3131: 126 chips, from chip 0 of 126 |
| 4 | `line_diff_manchester` | FPGA | **PASS** | Differential Manchester, table 0x2323: 127 chips, from chip 0 of 126 |
| 5 | `line_pwm_quarter` | FPGA | **PASS** | Pulse width 1/4 and 3/4, table 0x7171: 253 chips, from chip 0 of 253 |
| 6 | `line_no_name_1537` | FPGA | **PASS** | a coding with no textbook name, table 0x1537, k=3: 191 chips, from chip 0 of 191 |
| 7 | `midi` | FPGA | **PASS** | messages `[(144, 60, 100), (144, 64, 90)]` at 31,250 baud (1920 clocks per bit); the second note on running status |
| 8 | `lin_frame` | FPGA | **PASS** | slave model: frame `(0x22, b'\xa5Z', True)`, break 13.00 bit times (needs ≥ 12.9), no errors |
| 9 | `modbus_request` | FPGA | **PASS** | server model: request `1103006b0003`, 0 frames with a wrong CRC — the CRC-16 bytes come from the chip's CRC unit |
| 10 | `i2s` | FPGA | **PASS** | DAC model: left `80000001 12345678 deadbeef`, right `7ffffffe 9abcdef0 00c0ffee`, 29,297 frames per second |
| 11 | `wiegand` | FPGA | **PASS** | controller model: facility 90, card 49,980, both parity bits right, 26 pulses, no errors |
| 12 | `mdio_write` | FPGA | **PASS** (later on 31 Dec) | PHY model on the capture: the clause 22 write of 0x1200 into register 0 decoded as `('w', 0, 4608)`. No PHY answers the read, as expected with none fitted |
| 13 | `identify_fm0` | FPGA | **PASS** (later on 31 Dec) | the chip's edge stamps name Biphase-space (FM0), table 0x1313, 60,000.0 clocks per chip, 63 bits read; the analyzer's capture gives the same table; the chip then received a second frame with the table it found. Jumper on `ui[5]` (pin 11) |

Six line codes, MIDI, LIN, Modbus RTU, I2S and Wiegand therefore move from `model` to `FPGA`.
MDIO and `identify_fm0` joined them later the same day: **13 of the 13**.

## Later on 31 Dec: the pull-up, the jumper, and what this report had wrong

The bench was rewired after the first run, and these findings need correcting.

**The analyzer's wires are labelled 1-8; sigrok calls them D0-D7.** Wire N is D(N-1). This had gone
unnoticed, so the clip on wire 6 was recorded as D6 when sigrok sees it as D5. It is why
`mdio_write` first failed with an empty data line: the chip was driving `uio[0]` correctly (260
edges on it against 2,624 on MDC) while the capture was read from a channel with nothing on it.
With `wiring.json` corrected the demo passes. **The channel map above was measured through the same
off-by-one and should be re-measured before it is trusted again.**

**The captures were not failing because the analyzer degrades.** This report first blamed them on an
FX2 board that stops streaming. The real variable is the wait between arming sigrok and the protocol
starting: at `--la-settle 0.05` the capture times out every time; at 0.25 s or more it fires
reliably. One failure on 31 Dec was caused by passing 0.05 s. Re-run at `--rate 4e6 --la-settle
0.5`, `midi` and `mdio_write` both captured first time. The streaming limit is real but is not what
cost the retries.

**`ui[3]` is header pin 29 and the CP2102's TXD is already on it**, so the jumper could not be
fitted without unwiring the UART adapter. `--jumper-in N` now lands it on `ui[N]` instead. Fitted to
`ui[5]` (pin 11), `bringup/smoke.py --jumper --jumper-in 5` passes **15 of 15** — UART at 1 and 3
Mbaud and Manchester at 20 Mchip/s through the real pads — against 12 of 12 with no jumper. The
jumper is therefore proven.

**`identify_fm0` was failing on a fault in the demo, not in the chip.** It ended in `bridge: 'D 0 2
12c' -> 'E timeout'`, which this report first put down to the edge-capture read. The command says
otherwise: it asks for 2 words within 0x12c = 300 polls, and the edge capture reads one word at a
time. It is the last step, `LineRx.receive(2)`, whose default budget is 300 polls: a few
milliseconds over USB. The second frame is 64 bits of 2 chips of 60,000 clocks, 128 ms, so the read
could never succeed. The model runs the demo at 400 clocks per chip, where the frame fits, so it
passed there. The demo now waits 100,000 polls. On the same board and wiring, one after the other:
the old code failed with the same error, the new code passed 4 runs of 4.

Raw machine-written reports and console logs, one per batch, are next to this file:
`capture_report-line-codes-24MS.md`, `capture_report-protocols-16MS.md`,
`capture_report-wiegand-16MS.md`, `capture_report-modbus-16MS.md`, `capture_report-mdio-4MS.md`,
`capture_report-identify-4MS.md`, the matching `run-*.log`, and
`wiring.json` as it stood for this run.

## How it was run

```
# the six line codes: 8 clocks per chip is 7.5 Mchip/s, which needs the full 24 MS/s
python run.py --port COM7 --mhz 60 --la fx2lafw --rate 24e6 \
    --la-settle 0.12 --slack 0.05 --retries 10 \
    --only line_fm0 line_miller line_biphase_mark line_diff_manchester \
           line_pwm_quarter line_no_name_1537

# the rest: every symbol is microseconds long, so 16 MS/s is plenty and far more reliable
python run.py --port COM7 --mhz 60 --la fx2lafw --rate 16e6 \
    --la-settle 0.12 --slack 0.12 --retries 10 \
    --only midi lin_frame modbus_request i2s wiegand mdio_write
```

## What had to be fixed first

**The analyzer was reading the wrong pins.** `wiring.json` was wrong for six of its eight channels.
Each `uo` pin was driven high on its own by engine 0 and the channel that followed it recorded:

| Channel | `wiring.json` said | Actually carries |
|---|---|---|
| D0 | `uo[1]` | `uo[1]` |
| D1 | `uo[2]` | `uo[2]` |
| D2 | `uo[3]` | `uo[4]` |
| D3 | `uo[4]` | `uo[5]` |
| D4 | `uo[5]` | `uo[6]` |
| D5 | `uio[0]` | `uo[3]` |
| D6 | `uio[1]` | nothing: sits high, follows no pin |
| D7 | `uo[6]` | nothing: sits high, follows no pin |

The clips were presumably moved during the Ethernet rework of 29–30 Dec; the cause is not
established, only the map. `wiring.json` was corrected from this measurement, not from memory.
This is what made the six line codes fail: they record and trigger on `uo[3]`, which the file
placed on D2, and D2 carries `uo[4]`, which those demos never drive. `uio[0]` and `uio[1]` have no
clip at all, which is also why "D5 reads low although `uio[0]` has a pull-up" looked like a fault:
D5 is `uo[3]`, which the chip was holding low.

**The analyzer stops streaming, and the harness waited too long before starting the protocol.**
An FX2 board streams; it has no sample memory, so while it waits for its trigger it is sampling,
and on this host it stops after somewhere between 0.03 s and 16 s — variable run to run, and worse
the longer the session goes on. `la.arm()` waited a fixed 1.0 s after arming before the protocol
started, so the first edge often arrived after the analyzer had already given up, and sigrok-cli
exited successfully having written a 4-byte VCD containing only `#-1`. `read_vcd` then split on
`$enddefinitions`, which is not there, and raised `IndexError: list index out of range`.

Three changes in `capture/la.py` and `capture/run.py`:

- the wait before the protocol starts is now `--la-settle` (default 0.25 s, 0.12 s used here)
  instead of a fixed 1.0 s, and `--slack` shortens the capture that follows the trigger;
- a capture with no samples, and one that ends early because the analyzer stopped streaming, are
  both reported as what they are and retried (`--retries`, default 2). **A capture that arrived
  whole and then decoded wrongly is never retried**: that is a result, not a stall;
- `read_vcd` is no longer reached with an empty file, so the `IndexError` is now a sentence saying
  which pin and which channel to check.

## What the capture showed that the model never did

- **The analyzer, not the chip, is the limit of this bench.** At 24 MS/s this Saleae stops
  streaming after about 0.2–0.8 s and degrades over a session: late in the day a 0.25 s capture
  completed about one attempt in four (one of four tried back to back). The retry is what made the
  runs finish at all: `line_diff_manchester` passed on its tenth attempt, and `modbus_request`
  failed eleven attempts in a row in one batch and then passed on the fourth attempt of the next,
  with nothing changed but a 30-second pause. At 16 MS/s it is better but not well. Four of the
  eleven captures here end early — `line_pwm_quarter` holds 14.9 ms of the 51 ms asked for — and
  they still pass, because the protocol was over before the analyzer stopped. Nothing in this is
  a statement about the chip.
- **A capture is not the same as a decode.** `wiegand` failed once with "5 pulses, facility 5,
  card 0, parity wrong", which reads exactly like a chip fault. It was a capture cut off after
  23 ms of the 180 ms asked for: the first 5 of 26 pulses, decoded faithfully. That is why the
  truncation check above was added — on the model, a capture is never short.
- **`new_line_coding` cannot be checked at 16 MS/s.** It sends 6 clocks per chip, 10 Mchip/s, and
  16 MS/s is 1.6 samples per chip: it returned 116 chips of 128. It passes at 24 MS/s and passed
  on 21 Dec. A resolution floor, not a regression; worth remembering before reading a chip count
  as a chip fault.
- Nothing else surprising: every decode matched the model exactly, including the CRC-16 the chip's
  CRC unit appended to the Modbus request and the Miller, FM0, FM1, differential Manchester,
  pulse-width and no-name tables chip for chip.

## Still to do on the bench

- Move clips onto `uio[0]` and `uio[1]` (D6 and D7 are free) or record what they are really on.
- A faster analyzer would retire all of the flakiness above and let `uart_3M` and the line codes
  be checked with margin instead of at the resolution floor.
