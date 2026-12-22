#!/bin/sh
# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
# build.sh NAME: compile the chip's Verilog together with NAME.cpp into build/NAME
set -eu
cd "$(dirname "$0")"
mkdir -p build
verilator --cc --exe --build -O3 -CFLAGS "-O3 -I$PWD" --no-timing -Wno-fatal -Wno-lint \
  --x-initial unique --x-assign unique -DFUNCTIONAL -DSIM --top-module tt_um_tessera_het \
  ../src/*.v ../test/sram_model/*.v "$PWD/$1.cpp" -Mdir "$PWD/build/obj_$1" -o "$PWD/build/$1" \
  > build/verilator_$1.log 2>&1 || { tail -20 build/verilator_$1.log; exit 1; }
