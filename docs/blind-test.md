# Blind test: a protocol picked by someone else

The competition's main question is whether the chip can run protocols it was not designed for.
The strongest answer is one we did not choose. This is how we run that test and record it.

## Rules

1. **The picker is outside the team** and has not seen our backlog. They pick one protocol (or two)
   that is not already in `sdk/tessera/programs/` and send it by email or chat, so the time is recorded.
2. It must fit the chip's physical limits, which the picker is told: 24 digital pins at 3.3 V on the
   board, a 60 MHz clock, no analog. "Logic level" is fine (e.g. a transceiver on a Pmod).
3. **No change under `src/`.** Allowed: programs (`.tas`), line-coder tables, CRC settings, SDK
   drivers, device models and tests. The check is `git diff --stat <start>..<end> -- src` = empty.
4. The checker is written from the protocol's specification by someone other than the person who
   writes the firmware where possible, and never reuses the firmware's tables.
5. Time-boxed to one working day. A failure is recorded as honestly as a success, with what would have
   been needed.

## Record (one row per pick)

| Date | Picker | Protocol | Spec used | Start commit | End commit | Time | `src/` diff | Evidence level | Result and notes |
|---|---|---|---|---|---|---|---|---|---|
| | | | | | | | | | |

Keep the picker's message (or a screenshot) in `docs/reports/blind-test-<date>/`.

## If the picker wants ideas

Any of these would be new to the repo (a list to choose from is fine; the pick is theirs):
LIN, Wiegand (access-control readers), SENT (SAE J2716), MIDI, Modbus RTU, HDLC/SDLC framing,
I2S, SDI-12, Philips RC-5 or Sony SIRC infrared, MDIO/SMI, Manchester-coded RFID (EM4100),
ARINC 429, DShot (drone ESCs), Sega/SNES controller, DCF77 time-code decoding (from a receiver
module), or a made-up coding defined on the spot.
