# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""HAT against the Vaaman's parts (bounding boxes from Vicharak's STEP file). mm; z = 0 is the Vaaman's top surface."""
import sys
from placement import PL,Y0,W,H
SOCKET=float(sys.argv[1]) if len(sys.argv)>1 else 8.5   # plastic height of the 2x20 socket
BASE=2.54                                               # plastic base of the Vaaman's pin header
LEADS=2.0                                               # what sticks out below the HAT at through-hole parts
under=BASE+SOCKET; bad=0
print(f'HAT underside at z = {under:.2f}, covers x 0 to {W*.0254:.1f}, y {Y0} to {Y0+H*.0254:.1f}')
# name, [xmin, ymin, zmin, xmax, ymax, zmax] of the parts under the HAT, read from Vicharak's Vaaman_3D_file_V0.3.step
items=[["D22", [75.26, 80.04, -0.0, 76.96, 83.79, 1.2]], ["J1", [68.96, 78.73, -0.1, 72.95, 83.71, 2.9]], ["J17", [3.5, 79.4, -3.03, 54.3, 84.48, 8.91]], ["J16", [54.3, 79.4, -3.05, 67.0, 84.48, 8.89]], ["J15", [54.3, 74.32, -3.05, 67.0, 79.4, 8.89]], ["J11", [3.5, 74.32, -3.03, 54.3, 79.4, 8.91]], ["HDMI1", [78.16, 72.69, -0.57, 85.76, 81.99, 2.94]]]
for n,b in sorted(items,key=lambda t:-t[1][5]):
    if b[4]>Y0 and b[0]<W*.0254 and b[5]>1:
        g=under-b[5]; bad+=g<0.5; print(f'{"OK " if g>=0.5 else "HIT"} {n[:40]:40} x {b[0]:.1f}-{b[3]:.1f} y {b[1]:.1f}-{b[4]:.1f} top {b[5]:.2f} gap {g:.2f}')
over=[r for r,(x,y,a) in PL.items() if y*.0254+Y0<86 and r not in('J1',) and x*.0254<86]
print('parts above the Vaaman besides J1:',over or 'none')
x,y,_=PL['J1']; q=lambda k:(round((x-950+100*((k-1)//2))*.0254,2),round((y+(-50 if k%2 else 50))*.0254+Y0,2))
want={1:(4.77,80.67),2:(4.77,83.21),39:(53.03,80.67),40:(53.03,83.21)}
for k,w in want.items(): d=max(abs(q(k)[0]-w[0]),abs(q(k)[1]-w[1])); bad+=d>.05; print('pin',k,'HAT',q(k),'Vaaman',w,'OK' if d<=.05 else 'OFF')
print('FAILED' if bad else 'PASS',bad)
