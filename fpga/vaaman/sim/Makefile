# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
# FPGA build in simulation: make (needs cocotb and Icarus, like test/)
SIM ?= icarus
TOPLEVEL_LANG ?= verilog
SRC_DIR = $(PWD)/../../../src
RTL_DIR = $(PWD)/../rtl
VERILOG_SOURCES = $(RTL_DIR)/fpga_defines.v \
  $(addprefix $(SRC_DIR)/,sync2.v timebase.v fifo.v crc_unit.v linecoder.v linedec.v imem.v host_spi.v engine.v tt_um_tessera_het.v) \
  $(RTL_DIR)/tessera_vaaman_top.v $(PWD)/tb_vaaman.v
COMPILE_ARGS += -I$(SRC_DIR)
TOPLEVEL = tb_vaaman
COCOTB_TEST_MODULES = test_vaaman
SIM_BUILD = sim_build
include $(shell cocotb-config --makefiles)/Makefile.sim
