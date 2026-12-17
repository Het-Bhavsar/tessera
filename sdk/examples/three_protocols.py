"""Three engines, three protocols at once: UART TX, SPI (mode 3) and I2C (400 kHz)."""
from tessera import Tessera
from tessera.protocols import I2cHost, SpiHost, UartTx
from tessera.regs import ui, uio, uo
from tessera.sim import I2cTarget, wire

dev = Tessera()
wire(dev.model, uo(4), 5)                        # SPI MOSI looped back to MISO (ui5)
target = I2cTarget(dev.model, uio(0), uio(1), addr7=0x50)

uart = UartTx(dev, 0, tx=uo(1), baud=1_000_000)
spi = SpiHost(dev, 1, mosi=uo(4), sck=uo(5), miso=ui(5), mode=3)
i2c = I2cHost(dev, 2, sda=uio(0), scl=uio(1), hz=400_000)

uart.write(b"Tessera")
print("SPI loopback:", spi.transfer(b"\x12\x34"))
print("I2C ACKs:", i2c.write(0x50, 0x5C), "target saw", [hex(b) for b in target.bytes])
