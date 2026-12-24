# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Turns two-pin parts by 180 degrees while that shortens the total minimum spanning tree of the nets. Writes flip.json."""
import json,math,os
if os.path.exists('flip.json'): os.remove('flip.json')
import myroute; from placement import PL
from circuit import parts
two=[p['id'] for p in parts if len(p['pins'])==2 and p['id'][0] in 'RCJ']; P=[list(p[:5]) for p in myroute.pads() if p[2] not in('NC','GND')]
def mst(L):
    if len(L)<2: return 0
    D={i:math.dist(L[0],L[i]) for i in range(1,len(L))}; t=0
    while D:
        i=min(D,key=D.get); t+=D.pop(i)
        for j in D: D[j]=min(D[j],math.dist(L[i],L[j]))
    return t
net={}; of={}
for q in P: net.setdefault(q[2],[]).append(q); of.setdefault(q[0],[]).append(q)
cost=lambda ns:sum(mst([(q[3],q[4]) for q in net[n]]) for n in ns)
flip=set(); a=cost(net)
for _ in range(20):
    ch=0
    for r in two:
        ns={q[2] for q in of.get(r,[])}; c=cost(ns); x,y,_a=PL[r]
        def turn():
            for q in of.get(r,[]): q[3],q[4]=2*x-q[3],2*y-q[4]
        turn()
        if cost(ns)<c-1: flip^={r}; ch=1
        else: turn()
    if not ch: break
json.dump(sorted(flip),open('flip.json','w')); print('turned',len(flip),'parts, length %.2f -> %.2f m'%(a*2.54e-5,cost(net)*2.54e-5))
