#!/bin/sh
# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
# A real Linux network stack against the chip's Verilog. Needs root (it creates the interface
# `tessera0`), verilator, iproute2, iputils-ping, arping, python3.
set -eu
cd "$(dirname "$0")"
MAC=02:00:c0:a8:4d:42 CHIP=192.168.77.66 PC=192.168.77.1 IF=tessera0
./build.sh tapbridge
PYTHONPATH=../sdk python3 writes.py net $MAC $CHIP > build/net.txt
build/tapbridge $IF build/net.txt > build/bridge.log 2>&1 &
B=$!
trap 'kill $B 2>/dev/null || true' EXIT
sleep 1
ip link set $IF up
ip addr add $PC/24 dev $IF
sleep 1
fail=0
echo "== ping (Linux asks for the address with ARP first)"
ping -c 10 -i 0.2 -W 5 $CHIP || fail=1
echo "== ping with 200 bytes of data"
ping -c 5 -i 0.2 -W 5 -s 200 $CHIP || fail=1
echo "== the kernel's ARP table"
ip neigh show dev $IF
ip neigh show dev $IF | grep -qi "$CHIP lladdr $MAC" || fail=1
echo "== arping"
arping -c 3 -W 1 -I $IF $CHIP || fail=1
echo "== UDP echo through a normal socket"
python3 udp_echo.py $CHIP || fail=1
echo "== an address nobody has: must stay unanswered"
if ping -c 1 -W 2 192.168.77.67 > /dev/null; then echo "answered!"; fail=1; else echo "no answer"; fi
kill -INT $B; wait $B || fail=1
trap - EXIT
cat build/bridge.log
[ $fail = 0 ] && echo PASS || echo FAIL
exit $fail
