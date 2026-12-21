# Linux talks to the chip

Two tests in which the other end of the wire is a real Linux kernel, not our own test code. The chip
is its Verilog, compiled by Verilator. It is loaded once through its SPI pins, then the host port stays
silent: everything after that is the chip's own doing. Both run on GitHub on every change
(`.github/workflows/linux.yaml`).

| Script | What Linux does | What runs on the chip |
|---|---|---|
| `ping.sh` | finds the chip with ARP, pings it, and sends UDP packets to its echo port from a normal socket | [`eth/ip_echo.tas`](../sdk/tessera/programs/eth/ip_echo.tas), one engine |
| `usb.sh` | its USB driver enumerates the chip as a mouse, its HID driver reads the movements | [`usb/device_ls.tas`](../sdk/tessera/programs/usb/device_ls.tas), one engine; a second engine plays the movements from its memory |

```sh
sudo linux/ping.sh      # needs verilator, iproute2, iputils-ping, arping
sudo linux/usb.sh       # needs verilator, usbutils and the kernel modules vhci-hcd and usbhid
```

**What is real and what is not.** The kernel, its drivers and the command-line tools are real. The
wire is simulated at logic level: `tapbridge.cpp` turns Ethernet frames into 10BASE-T Manchester and
back, and `usbbridge.cpp` is the packet layer of a low-speed USB host (reset, keep-alives, tokens,
CRCs, bit stuffing, retries). Both are written from the standards and share no code with the SDK. The
kernel sends every USB request except SET_ADDRESS, which its virtual port keeps to itself, so the
bridge sends that one. This is not a test of voltages, transformers or a real PC port: that needs the
FPGA board.

`usb_selftest.py` checks the USB bridge without the kernel module (it plays the kernel's end of the
socket).
