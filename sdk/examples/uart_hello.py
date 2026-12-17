"""Send "hello" over UART at 115200 baud on uo[1] and decode it from the pin.
Runs on the simulated chip; pass a serial port to run on hardware:  python uart_hello.py [PORT]"""
import sys

from tessera import Tessera
from tessera.decode import uart_decode
from tessera.protocols import UartTx
from tessera.regs import uo
from tessera.sim import Recorder

dev = Tessera.serial(sys.argv[1]) if len(sys.argv) > 1 else Tessera()
rec = Recorder(dev.model, {"tx": uo(1)}) if dev.model else None
uart = UartTx(dev, eng=0, tx=uo(1), baud=115_200)
uart.write(b"hello")
if rec:
    dev.wait(11 * uart.bit * 6)
    print(bytes(uart_decode(rec["tx"], uart.bit)[0]))
    rec.write_vcd("uart_hello.vcd")
