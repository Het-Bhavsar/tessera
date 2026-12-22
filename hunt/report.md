98 of 111 changes caught.

| Word | Change | Caught | Random cases | Replays | ms at 60 MHz | Shortest failing case |
|---|---|---|---|---|---|---|
|  | nothing (a good memory) | no | | | 400 | |
| 0 | `set pins, 1` taken out | no | | | 400 | |
| 0 | `set pins, 1` became `set pins, 0` | no | | | 400 | |
| 1 | `set pindirs, 1` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 1 | `set pindirs, 1` became `set pindirs, 0` | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 2 | `set y, 0` taken out | no | | | 400 | |
| 2 | `set y, 0` became `set y, 1` | no | | | 400 | |
| 3 | `set pins, 1` taken out | no | | | 400 | |
| 3 | `set pins, 1` became `set pins, 0` | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 4 | `wait 1 pin 0` taken out | no | | | 400 | |
| 5 | `wait 0 pin 0` taken out | no | | | 400 | |
| 6 | `jmp pin, 8` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 7 | `jmp 3` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 8 | `wait 0 pin 1` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 9 | `set x, 7` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1604 repeats) |
| 9 | `set x, 7` became `set x, 6` | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 10 | `wait 1 pin 1` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 11 | `in pins, 1` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 12 | `wait 0 pin 1` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 13 | `jmp x--, 10` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 14 | `mov x, isr` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 15 | `and x, 255` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 15 | `and x, 255` became `and x, 254` | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 16 | `xor x, 160` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 16 | `xor x, 160` became `xor x, 161` | yes | 1 | 59 | 3 | the four writes that start every replay (970 repeats) |
| 17 | `jmp !x, 21` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 18 | `sub x, 1` taken out | yes | 1 | 69 | 51 | read 1 at 0 (75 repeats) |
| 18 | `sub x, 1` became `sub x, 0` | yes | 1 | 69 | 51 | read 1 at 0 (75 repeats) |
| 19 | `jmp !x, 61` taken out | yes | 1 | 69 | 51 | read 1 at 0 (75 repeats) |
| 20 | `jmp 3` taken out | no | | | 400 | |
| 21 | `set x, 1` taken out | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 21 | `set x, 1` became `set x, 0` | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 22 | `st [127], x` taken out | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 23 | `set pins, 0` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 23 | `set pins, 0` became `set pins, 1` | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 24 | `wait 1 pin 1` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 25 | `wait 0 pin 1` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (970 repeats) |
| 26 | `set pins, 1` taken out | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 26 | `set pins, 1` became `set pins, 0` | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 27 | `wait 1 pin 1` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 28 | `mov x, pins` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (970 repeats) |
| 29 | `in x, 1` taken out | yes | 1 | 81 | 66 | read 1 at 0 (73 repeats) |
| 30 | `and x, 1` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (970 repeats) |
| 30 | `and x, 1` became `and x, 0` | yes | 1 | 59 | 5 | the four writes that start every replay (668 repeats) |
| 31 | `jmp !x, 39` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (970 repeats) |
| 32 | `mov x, pins` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 33 | `and x, 3` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 33 | `and x, 3` became `and x, 2` | yes | 1 | 59 | 5 | the four writes that start every replay (668 repeats) |
| 34 | `xor x, 3` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 34 | `xor x, 3` became `xor x, 2` | yes | 1 | 59 | 5 | the four writes that start every replay (668 repeats) |
| 35 | `jmp !x, 32` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 36 | `xor x, 1` taken out | yes | 1 | 135 | 65 | the four writes that start every replay (1 repeats) |
| 36 | `xor x, 1` became `xor x, 0` | yes | 1 | 135 | 65 | the four writes that start every replay (1 repeats) |
| 37 | `jmp !x, 8` taken out | yes | 1 | 135 | 65 | the four writes that start every replay (1 repeats) |
| 38 | `jmp 45` taken out | no | | | 400 | |
| 39 | `mov x, pins` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1462 repeats) |
| 40 | `and x, 3` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1462 repeats) |
| 40 | `and x, 3` became `and x, 2` | yes | 1 | 59 | 3 | the four writes that start every replay (1074 repeats) |
| 41 | `xor x, 2` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1462 repeats) |
| 41 | `xor x, 2` became `xor x, 3` | yes | 1 | 59 | 3 | the four writes that start every replay (970 repeats) |
| 42 | `jmp !x, 39` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1462 repeats) |
| 43 | `xor x, 1` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1018 repeats) |
| 43 | `xor x, 1` became `xor x, 0` | yes | 1 | 59 | 3 | the four writes that start every replay (1018 repeats) |
| 44 | `jmp !x, 3` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1018 repeats) |
| 45 | `set x, 6` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 45 | `set x, 6` became `set x, 7` | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 46 | `wait 1 pin 1` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 47 | `in pins, 1` taken out | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 48 | `wait 0 pin 1` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
| 49 | `jmp x--, 46` taken out | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 50 | `ld x, [127]` taken out | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 51 | `jmp !x, 57` taken out | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 52 | `mov y, isr` taken out | yes | 1 | 73 | 60 | read 1 at 0 (72 repeats) |
| 53 | `and y, 255` taken out | no | | | 400 | |
| 53 | `and y, 255` became `and y, 254` | yes | 1 | 81 | 65 | write 00 at 9; read on 1 (70 repeats) |
| 54 | `set x, 0` taken out | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 54 | `set x, 0` became `set x, 1` | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 55 | `st [127], x` taken out | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 56 | `jmp 23` taken out | yes | 1 | 83 | 68 | read 3 at 2 (68 repeats) |
| 57 | `stb [y + 512], isr` taken out | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 58 | `add y, 1` taken out | yes | 1 | 77 | 63 | read 1 at 0 (73 repeats) |
| 58 | `add y, 1` became `add y, 0` | yes | 1 | 77 | 63 | read 1 at 0 (73 repeats) |
| 59 | `and y, 255` taken out | no | | | 400 | |
| 59 | `and y, 255` became `and y, 254` | yes | 1 | 77 | 63 | read 1 at 0 (73 repeats) |
| 60 | `jmp 23` taken out | yes | 1 | 59 | 7 | the four writes that start every replay (507 repeats) |
| 61 | `set pins, 0` taken out | yes | 4 | 272 | 82 | read 1 at 0 (197 repeats) |
| 61 | `set pins, 0` became `set pins, 1` | yes | 4 | 272 | 82 | read 1 at 0 (197 repeats) |
| 62 | `wait 1 pin 1` taken out | yes | 1 | 69 | 51 | read 1 at 0 (136 repeats) |
| 63 | `wait 0 pin 1` taken out | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 64 | `ldb x, [y + 512]` taken out | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 65 | `add y, 1` taken out | yes | 1 | 81 | 66 | read 2 at 0 (70 repeats) |
| 65 | `add y, 1` became `add y, 0` | yes | 1 | 81 | 66 | read 2 at 0 (70 repeats) |
| 66 | `and y, 255` taken out | no | | | 400 | |
| 66 | `and y, 255` became `and y, 254` | yes | 1 | 81 | 66 | read 3 at 0 (68 repeats) |
| 67 | `shl x, 24` taken out | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 67 | `shl x, 24` became `shl x, 25` | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 68 | `mov osr, x` taken out | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 69 | `set x, 7` taken out | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 69 | `set x, 7` became `set x, 6` | yes | 1 | 81 | 66 | read 2 at 0 (70 repeats) |
| 70 | `out pins, 1` taken out | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 71 | `wait 1 pin 1` taken out | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 72 | `wait 0 pin 1` taken out | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 73 | `jmp x--, 70` taken out | yes | 1 | 73 | 60 | read 1 at 0 (73 repeats) |
| 74 | `set pins, 1` taken out | no | | | 400 | |
| 74 | `set pins, 1` became `set pins, 0` | yes | 1 | 59 | 8 | the four writes that start every replay (518 repeats) |
| 75 | `wait 1 pin 1` taken out | yes | 2 | 154 | 100 | read 2 at 0 (255 repeats) |
| 76 | `mov x, pins` taken out | yes | 1 | 81 | 66 | read 2 at 0 (70 repeats) |
| 77 | `and x, 1` taken out | yes | 1 | 81 | 66 | read 2 at 0 (70 repeats) |
| 77 | `and x, 1` became `and x, 0` | yes | 1 | 59 | 7 | the four writes that start every replay (713 repeats) |
| 78 | `wait 0 pin 1` taken out | yes | 1 | 81 | 66 | read 2 at 0 (70 repeats) |
| 79 | `jmp !x, 64` taken out | yes | 1 | 81 | 66 | read 2 at 0 (70 repeats) |
| 80 | `jmp 3` taken out | yes | 1 | 59 | 3 | the four writes that start every replay (1760 repeats) |
