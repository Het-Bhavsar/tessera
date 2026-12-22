#!/bin/sh
# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
# Compile the chip's Verilog into build/librtl.so (needs Verilator)
set -eu
cd "$(dirname "$0")"
mkdir -p build
verilator --cc --build -O3 -CFLAGS "-O3 -fPIC" --no-timing -Wno-fatal -Wno-lint \
  --x-initial unique --x-assign unique -DFUNCTIONAL -DSIM --top-module tt_um_tessera_het \
  ../src/*.v ../test/sram_model/*.v -Mdir "$PWD/build/obj" > build/verilator.log 2>&1 \
  || { tail -20 build/verilator.log; exit 1; }
V=$(verilator --getenv VERILATOR_ROOT)
g++ -O3 -fPIC -shared -std=c++17 -I"$V/include" -I"$V/include/vltstd" -Ibuild/obj rtl.cpp \
  build/obj/Vtt_um_tessera_het__ALL.a build/obj/libverilated.a -o build/librtl.so -lpthread
