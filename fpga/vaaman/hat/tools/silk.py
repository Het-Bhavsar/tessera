# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Places reference designators and labels where they cover no pad, part or other text. Writes silk.json for silk.js."""
import json,math
from circuit import parts; from placement import PL,W,H,OUTLINE
from shapely.geometry import Polygon,box as Box
from shapely.prepared import prep
INNER=prep(Polygon(OUTLINE).buffer(-12,join_style=2))
geo={f['ref']:f for f in json.load(open('geometry.json'))['footprints']}; P={p['id']:p for p in parts}
def tf(r,u,v): x,y,a=PL[r]; c,s=round(math.cos(math.radians(a))),round(math.sin(math.radians(a))); return x+u*c-v*s,y+u*s+v*c
def box(r):
    b=geo[r]['bbox'] if r in geo else dict(x1=-108,y1=-108,x2=108,y2=108); q=[tf(r,u,v) for u in(b['x1'],b['x2']) for v in(b['y1'],b['y2'])]
    return [min(t[0] for t in q),min(t[1] for t in q),max(t[0] for t in q),max(t[1] for t in q)]
def pad(r,n): p=next(p for p in geo[r]['pads'] if str(p['num'])==str(n)); return tf(r,*p['at'])
_a=box('A1'); _y=(_a[1]+_a[3])/2
occ=[(b[0]+4,b[1]+4,b[2]-4,b[3]-4) for b in [box(r) for r in PL if r!='A1']+[[_a[0],_y-405,_a[2],_y-295],[_a[0],_y+295,_a[2],_y+405]]]; out=[]; lost=[]   # the Pico stands on sockets: text fits between its pin rows
def free(b): return INNER.contains(Box(*b)) and not any(b[0]<o[2] and o[0]<b[2] and b[1]<o[3] and o[1]<b[3] for o in occ)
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
def beside(r,n,t,dirs,size=40):
    x,y=pad(r,n); put(t,[(x+dx*g,y+dy*g,dx,dy,0) for g in(42,50,65,90,130,330) for dx,dy in dirs],size)
for k in range(8): beside('J3',k+1,f"D{k}",[(0,1)])
for k in(9,10): beside('J3',k,"G",[(0,1)])
put("3.3 V ONLY",[(x/.0254,y/.0254,0,0,0) for y in(11.4,11.6,11.2,8.2) for x in(34,30,24,12.5)],50)
for r in('J1','J2'):
    for k in(1,2): beside(r,k,str(k),[(-1,0),(1,0),(0,-1),(0,1)])
def name(r,t,size=45): put(t,around(r,(8,25,45,65,85,110,140,170,220,260)),size)
for r,t in(('U1','CAN A'),('U2','CAN B'),('U3','RS-485'),('U9','RS-485 RX'),('U4','ETH RX'),('U10','SW LOOP IR'),('U11','SW I2C CAN'),('U12','SW USB FL'),('U5','24C02'),('U6','FLASH'),('U8','DS18B20'),('U7','IR RX'),('D9','IR TX'),('D10','RGB'),('SW1','RESET'),('J2','EXPANSION'),('J3','ANALYZER'),('TP1','GND'),('TP2','GND'),('TP3','GND')): name(r,t)
rest=[r for r in PL if r[0]!='H']; rest.sort(key=lambda r:(r[0] in 'RC',r))
for r in rest: put(r,around(r,(8,25,45,65,85)),40,r)
u=1/.0254
put("TESSERA",[(75*u,83*u,0,0,0),(75*u,82.6*u,0,0,0)],70); put("HAT v0.4",[(75*u,80.6*u,0,0,0)],55); put("DRAFT",[(75*u,78.6*u,0,0,0)],45)
hide=[r for r in PL if not any(o['ref']==r and o['text']==r for o in out)]
json.dump(dict(texts=[o for o in out if o['text']!=o['ref']],refs=[o for o in out if o['text']==o['ref']],hide=hide),open('silk.json','w'))
print(len(out),'texts placed; no room for:',lost)
