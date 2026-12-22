#!/bin/sh
# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
# Compile the chip's Verilog together with hunt.cpp into build/hunt
set -eu
cd "$(dirname "$0")"
mkdir -p build
verilator --cc --exe --build -O3 -CFLAGS "-O3 -march=native" --no-timing -Wno-fatal -Wno-lint \
  --x-initial unique --x-assign unique -DFUNCTIONAL -DSIM --top-module tt_um_tessera_het \
  ../src/*.v ../test/sram_model/*.v "$PWD/hunt.cpp" -Mdir "$PWD/build/obj" -o "$PWD/build/hunt" \
  > build/verilator.log 2>&1 || { tail -20 build/verilator.log; exit 1; }
