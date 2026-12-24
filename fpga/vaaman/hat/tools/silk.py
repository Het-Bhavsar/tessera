# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Places reference designators and labels where they cover no pad, part or other text. Writes silk.json for silk.js."""
import json,math
from circuit import parts; from placement import PL,W,H
geo={f['ref']:f for f in json.load(open('geometry.json'))['footprints']}; P={p['id']:p for p in parts}
def tf(r,u,v): x,y,a=PL[r]; c,s=round(math.cos(math.radians(a))),round(math.sin(math.radians(a))); return x+u*c-v*s,y+u*s+v*c
def box(r):
    b=geo[r]['bbox'] if r in geo else dict(x1=-118,y1=-118,x2=118,y2=118); q=[tf(r,u,v) for u in(b['x1'],b['x2']) for v in(b['y1'],b['y2'])]
    return [min(t[0] for t in q),min(t[1] for t in q),max(t[0] for t in q),max(t[1] for t in q)]
def pad(r,n): p=next(p for p in geo[r]['pads'] if str(p['num'])==str(n)); return tf(r,*p['at'])
occ=[(b[0]+4,b[1]+4,b[2]-4,b[3]-4) for b in map(box,PL)]; out=[]; lost=[]
def free(b): return b[0]>12 and b[1]>12 and b[2]<W-12 and b[3]<H-12 and not any(b[0]<o[2] and o[0]<b[2] and b[1]<o[3] and o[1]<b[3] for o in occ)
def put(text,cands,size,ref=None):
    for s in(size,40):
        w,h=len(text)*s*.72,s*1.05
        for x,y,ax,ay,rot in cands:            # anchor point, direction in which the text extends (-1,0,1), rotation
            a,b=(w,h) if rot==0 else (h,w); cx,cy=x+ax*a/2,y+ay*b/2; q=(cx-a/2,cy-b/2,cx+a/2,cy+b/2)
            if free(q): occ.append(q); out.append(dict(text=text,x=round(cx,1),y=round(cy,1),rot=rot,size=s,ref=ref)); return True
    lost.append(text); return False
def around(r,far=(8,45,85,125)):
    b=box(r); cx,cy=(b[0]+b[2])/2,(b[1]+b[3])/2; L=[]
    for g in far:
        for x,y,ax,ay in((cx,b[3]+g,0,1),(cx,b[1]-g,0,-1),(b[0],b[3]+g,1,1),(b[2],b[3]+g,-1,1),(b[0],b[1]-g,1,-1),(b[2],b[1]-g,-1,-1),(b[2]+g,cy,1,0),(b[0]-g,cy,-1,0)): L+=[(x,y,ax,ay,0)]
        for x,y,ax,ay in((cx,b[1]-g,0,-1),(cx,b[3]+g,0,1),(b[2]+g,cy,1,0),(b[0]-g,cy,-1,0)): L+=[(x,y,ax,ay,90)]
    return L
SH={"JP1":"RST","JP2":"LOOP1","JP3":"LOOP2","JP4":"D4","JP5":"D6","JP6":"CP RXD","JP7":"CP TXD","JP8":"CANA TX","JP9":"CANA RX","JP10":"CANB TX","JP11":"CANB RX","JP12":"485 RO","JP13":"485 DI","JP14":"485 DE","JP15":"RCV RO","JP16":"RCV A","JP17":"RCV B","JP18":"ETH TD+","JP19":"ETH TD-","JP20":"SDA","JP21":"SCL","JP22":"EE SDA","JP23":"EE SCL","JP24":"USB D-","JP25":"USB D+","JP26":"CS","JP27":"CLK","JP28":"DI","JP29":"DO","JP30":"120R","JP31":"120R","JP32":"120R","JP33":"MO1","JP34":"MO2","JP35":"MO3","JP36":"MI1","JP37":"MI2","JP38":"MI3","JP39":"IR TX","JP40":"IR RX","JP41":"1W","JP42":"RGB"}
def beside(r,n,t,dirs,size=40):
    x,y=pad(r,n); put(t,[(x+dx*g,y+dy*g,dx,dy,0) for g in(50,65,90,130,330) for dx,dy in dirs],size)
for r,t in(('J5','HLG'),('J6','ABG')):
    for k in(1,2,3): x,y=pad(r,k); put(t[k-1],[(box(r)[2]+g,y,1,0,0) for g in(6,14,24)] if r=='J5' else [(box(r)[0]-g,y,-1,0,0) for g in(6,14,24)],45)
put("CAN",[(box('J5')[0]+20,box('J5')[1]-6,1,-1,0),(box('J5')[0]+20,box('J5')[3]+6,1,1,0)],45); put("RS-485",[(box('J6')[0]+20,box('J6')[3]+6,1,1,0),(box('J6')[0]+20,box('J6')[1]-6,1,-1,0)],45)
for k in range(8): beside('J3',k+1,f"D{k}",[(0,1),(0,-1)])
for k in(9,10): beside('J3',k,"G",[(0,1),(0,-1)])
for k,t in((1,"RXD"),(2,"TXD"),(3,"GND")): beside('J4',k,t,[(-1,0),(1,0)])
b=box('J2'); put("3.3 V ONLY",[(b[0]-g,(b[1]+b[3])/2,-1,0,90) for g in(4,10)]+[((b[0]+b[2])/2,b[1]-g,0,-1,0) for g in(8,40)]+[(b[2],b[3]+g,-1,1,0) for g in(8,40)],50)
for r in('J1','J2'):
    for k in(1,2): beside(r,k,str(k),[(-1,0),(1,0),(0,-1),(0,1)])
for r in('JP4','JP5','JP14','JP16','JP17'): beside(r,1,"1",[(-1,0),(1,0),(0,1),(0,-1)],40)
for r in sorted(SH,key=lambda r:(r not in('JP3','JP41','JP28','JP34'),-len(SH[r]))): put(f"{r[2:]} {SH[r]}",around(r,(8,25,45,65,85,110,140,170)),40,r)
rest=[r for r in PL if r not in SH and r[0]!='H']; rest.sort(key=lambda r:(r[0] in 'RC',r))
for r in rest: put(r,around(r),40,r)
put("TESSERA HAT v0.2 DRAFT",[(x,y,1,1,0) for y in range(3500,2000,-20) for x in range(2300,3000,50)]+[(x,y,1,1,0) for y in range(600,1000,20) for x in range(1000,3000,50)],70)
put("VAAMAN J17, SOCKET BELOW",[(x,y,1,1,0) for y in(40,80,120,20) for x in range(2180,2700,20)],40)
hide=[r for r in PL if not any(o['ref']==r and o['text']==r for o in out)]
json.dump(dict(texts=[o for o in out if o['text']!=o['ref']],refs=[o for o in out if o['text']==o['ref']],hide=hide),open('silk.json','w'))
print(len(out),'texts placed; no room for:',lost)
