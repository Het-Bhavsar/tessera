# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""draw.py RANDOMNESS: the eight protocols that a public random number picks from pool.txt."""
import hashlib
import os
import sys

pool = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "pool.txt")).read().split()
for name in sorted(pool, key=lambda n: hashlib.sha256((sys.argv[1] + n).encode()).hexdigest())[:8]:
    print(name)
