# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Tessera SDK: assembler, golden model, chip simulator, host API and protocol drivers for
the Tessera programmable protocol-emulator ASIC (IHP SG13CMOS5L, Tiny Tapeout).

    from tessera import Tessera
    from tessera.protocols import UartTx
    from tessera.regs import uo
    dev = Tessera()                     # simulated chip; Tessera.serial(port) for hardware
    UartTx(dev, eng=0, tx=uo(1), baud=115200).write(b"hello")
"""

from .asm import AsmError, assemble, assemble_file, disassemble
from .chip_model import ChipModel
from .device import Tessera, TesseraError
from .transport import ModelTransport, SerialTransport

__version__ = "0.2.0"
__all__ = ["Tessera", "TesseraError", "ChipModel", "ModelTransport", "SerialTransport",
           "assemble", "assemble_file", "disassemble", "AsmError"]
