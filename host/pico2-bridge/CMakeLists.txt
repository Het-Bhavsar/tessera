# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
cmake_minimum_required(VERSION 3.13)
set(PICO_BOARD pico2 CACHE STRING "Board")
include($ENV{PICO_SDK_PATH}/external/pico_sdk_import.cmake)
project(tessera_bridge C CXX ASM)
pico_sdk_init()
add_executable(tessera_bridge main.c bridge.c)
target_link_libraries(tessera_bridge pico_stdlib hardware_spi hardware_clocks)
pico_enable_stdio_usb(tessera_bridge 1)
pico_enable_stdio_uart(tessera_bridge 0)
pico_add_extra_outputs(tessera_bridge)
