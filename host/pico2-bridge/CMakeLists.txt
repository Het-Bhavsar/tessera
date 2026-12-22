# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
cmake_minimum_required(VERSION 3.13)
set(PICO_BOARD pico2 CACHE STRING "Board")
include($ENV{PICO_SDK_PATH}/external/pico_sdk_import.cmake)
project(tessera_bridge C CXX ASM)
pico_sdk_init()
add_executable(tessera_bridge main.c bridge.c i2c_part.c i2c_mem.c)
pico_generate_pio_header(tessera_bridge ${CMAKE_CURRENT_LIST_DIR}/tessera_spi.pio)
target_link_libraries(tessera_bridge pico_stdlib hardware_pio hardware_clocks
                      hardware_i2c pico_i2c_slave pico_multicore)
pico_enable_stdio_usb(tessera_bridge 1)
pico_enable_stdio_uart(tessera_bridge 0)
pico_add_extra_outputs(tessera_bridge)
