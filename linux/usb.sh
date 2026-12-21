#!/bin/sh
# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
# Linux's own USB and HID drivers against the chip's Verilog, through the kernel's virtual USB
# port. Needs root, verilator, usbutils, python3 and the kernel modules vhci-hcd and usbhid.
set -eu
cd "$(dirname "$0")"
modprobe vhci-hcd
modprobe usbhid
modprobe evdev 2>/dev/null || true
./build.sh usbbridge
PYTHONPATH=../sdk python3 writes.py mouse > build/mouse.txt
dmesg --clear || true
build/usbbridge build/mouse.txt > build/usb.log 2>&1 &
B=$!
trap 'kill -INT $B 2>/dev/null || true; cat build/usb.log; dmesg | tail -40' EXIT
fail=0
for i in $(seq 60); do
  grep -qs Tessera /sys/bus/usb/devices/*/product && ls /dev/input/event* >/dev/null 2>&1 &&
    grep -q 'Name="Tessera"' /proc/bus/input/devices && break
  sleep 1
done
echo "== kernel log"; dmesg | grep -iE "usb|hid|input" | tail -20
echo "== lsusb"; lsusb -d 1209:0001 || fail=1
lsusb -v -d 1209:0001 2>/dev/null | grep -E "bcdUSB|iProduct|bInterfaceProtocol|bInterval|MaxPower|wDescriptorLength" || true
echo "== the mouse, read from /dev/input"
PYTHONPATH=../sdk python3 read_mouse.py || fail=1
kill -INT $B; wait $B || fail=1
trap - EXIT
echo "== bridge"; cat build/usb.log
[ $fail = 0 ] && echo PASS || echo FAIL
exit $fail
