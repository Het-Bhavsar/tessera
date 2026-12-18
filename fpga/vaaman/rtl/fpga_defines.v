// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
//
// FPGA build switch. Listed first in the Efinity project so the define reaches every file of
// the compilation unit (src/imem.v then infers block RAM instead of the IHP SRAM macro).
`define TESSERA_FPGA
