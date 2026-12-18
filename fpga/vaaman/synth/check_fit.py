# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Reads Yosys' utilization.txt and checks it against the Trion T120 (Efinix Trion overview:
112,128 logic elements). Each engine's 256x32 program memory must land in EFX_RAM_5K blocks."""

import re
import sys

T120_LE = 112_128
text = open(sys.argv[1] if len(sys.argv) > 1 else "utilization.txt").read()
count = {m.group(1): int(m.group(2)) for m in re.finditer(r"(EFX_\w+)\s+(\d+)", text)}
lut, ff, ram = count.get("EFX_LUT4", 0), count.get("EFX_FF", 0), count.get("EFX_RAM_5K", 0)
print(f"EFX_LUT4 {lut} ({100 * lut / T120_LE:.1f} % of {T120_LE} LEs), EFX_FF {ff}, "
      f"EFX_ADD {count.get('EFX_ADD', 0)}, EFX_RAM_5K {ram}")
assert ram >= 6, "program memories were not inferred as block RAM (expected 2 x EFX_RAM_5K per engine)"
assert lut < T120_LE // 2, "design should use well under half of the T120"
print("fits")
