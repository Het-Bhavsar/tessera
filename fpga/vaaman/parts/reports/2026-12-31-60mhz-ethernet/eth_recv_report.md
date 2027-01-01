# 10BASE-T both ways at once: 12,000 of 12,000, and why it was not before

Vaaman V0.3 at 60 MHz, build `tessera_vaaman_60mhz_isa1_efdfd15_seed0.hex` (ISA v1). Wires as on 29 Dec, `--not-inverted`.

## The run after the fix

2026-12-31 22:49:58

| Check | Result | Detail |
|---|---|---|
| link | PASS |  |
| receive | PASS | 12000 of 12000 right, 0 with a checksum error, 0 wrong with a good checksum, 0 twice; 0 frames of the computer's own |
| the link never dropped, the computer never restarted | PASS | up since 2026-12-31 17:46:52 |
| link, full duplex | PASS |  |
| both ways: receive | PASS | 12000 of 12000 right, 0 with a checksum error, 0 wrong with a good checksum, 0 twice; 0 frames of the computer's own |
| both ways: send | PASS | 12000 of 12000 right, 12000 received, 0 CRC errors |
| both ways: no link drop, no restart | PASS | up since 2026-12-31 17:46:52 |

The computer's port counted 0 failed transmissions in both parts ([log](eth_recv_run3.log)).

## What was wrong

**Our test script, not the chip and not the wiring.** For the second part the script asked the computer for full duplex while
the link was up. The port (Rockchip GMAC, Linux driver `stmmac`) then says full duplex, but its MAC stays at half duplex. In
half duplex a frame arriving while one is being sent is a collision, so whenever the chip happened to send at that moment, the
computer cut its own frame short. The chip received exactly what was on the wire and refused it by the checksum.

[Measured](full_duplex_cause.log), both sides sending without a pause:

| How full duplex is set | Linux says | MAC control register, duplex bit (11) | Frames the computer sent whole |
|---|---|---|---|
| link stays up (old script) | full | `0x0061840C`, **0** | 0 of 107 |
| port taken down and up (`Linux.full_duplex()`) | full | `0x00618C0C`, 1 | 4,695 of 4,695 |

It also explains the runs before the fix ([1](eth_recv_run1.log), [2](eth_recv_run2.log): 11,997 and 11,998 of 12,000):

- damage only in the both-ways part, always a frame cut short with a perfect start;
- the computer's MAC had counted 4 bad frames with 5,098 bytes. Four of the five damaged frames measured 1,384, 1,482, 1,153 and
  1,095 bytes at the chip: 5,098 plus 4 bytes for each frame. The fifth was 59 bytes long: in half duplex a frame hit within its
  first 64 bytes is sent again and not counted as failed;
- [`eth_duplex.py`](../../eth_duplex.py) found 0 of 24,000 damaged, because its port came up in full duplex.

The 5 damaged frames of 29 Dec look the same and came from the same script.
