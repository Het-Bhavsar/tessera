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
def tidy(r):                 # lying jumpers: label left, else right; standing jumpers: turned label above, else below
    b=box(r); cx,cy=(b[0]+b[2])/2,(b[1]+b[3])/2
    return [q for g in(6,12) for q in(((b[0]-g,cy,-1,0,0),(b[2]+g,cy,1,0,0)) if b[2]-b[0]>b[3]-b[1] else ((cx,b[3]+g,0,1,90),(cx,b[1]-g,0,-1,90)))]
SH={"JP1":"RST","JP2":"LOOP","JP3":"LOOP","JP4":"D4","JP5":"D6","JP6":"RXD","JP7":"TXD","JP8":"CANA TX","JP9":"CANA RX","JP10":"CANB TX","JP11":"CANB RX","JP12":"RO","JP13":"DI","JP14":"DE","JP15":"RXO","JP16":"RXA","JP17":"RXB","JP18":"TD+","JP19":"TD-","JP20":"SDA","JP21":"SCL","JP22":"ESDA","JP23":"ESCL","JP24":"USB D-","JP25":"USB D+","JP26":"CS","JP27":"CLK","JP28":"DI","JP29":"DO","JP30":"120R","JP31":"120R","JP32":"120R","JP33":"MO1","JP34":"MO2","JP35":"MO3","JP36":"MI1","JP37":"MI2","JP38":"MI3","JP39":"IRT","JP40":"IRR","JP41":"1W","JP42":"RGB"}
def beside(r,n,t,dirs,size=40):
    x,y=pad(r,n); put(t,[(x+dx*g,y+dy*g,dx,dy,0) for g in(50,65,90,130,330) for dx,dy in dirs],size)
for r,t in(('J5','HLG'),('J6','ABG')):
    for k in(1,2,3): x,y=pad(r,k); put(t[k-1],[(x,box(r)[3]+g,0,1,0) for g in(2,5,9)],45)
for r,t in(('J5','CAN'),('J6','485')): put(t,[((pad(r,1)[0]+pad(r,2)[0])/2+d,box(r)[3]+g,0,1,0) for g in(2,5,9) for d in(0,200)],40)
for k in range(8): beside('J3',k+1,f"D{k}",[(-1,0),(1,0)])
for k in(9,10): beside('J3',k,"G",[(-1,0),(1,0)])
for k,t in((1,"RXD"),(2,"TXD"),(3,"GND")): beside('J4',k,t,[(0,1),(0,-1)])
b=box('J2'); put("3.3 V ONLY",[(b[0]-g,(b[1]+b[3])/2,-1,0,90) for g in(4,10)]+[((b[0]+b[2])/2,b[1]-g,0,-1,0) for g in(8,40)]+[(b[2],b[3]+g,-1,1,0) for g in(8,40)],50)
for r in('J1','J2'):
    for k in(1,2): beside(r,k,str(k),[(-1,0),(1,0),(0,-1),(0,1)])
for r in('JP4','JP5','JP14','JP16','JP17'): beside(r,1,"1",[(-1,0),(1,0),(0,1),(0,-1)],40)
for r in sorted(SH,key=lambda r:(r not in('JP3','JP41','JP28','JP34'),-len(SH[r]))): put(f"{r[2:]} {SH[r]}",tidy(r)+around(r,(8,25,45,65,85,110,140,170)),40,r)
rest=[r for r in PL if r not in SH and r[0]!='H']; rest.sort(key=lambda r:(r[0] in 'RC',r))
for r in rest: put(r,around(r),40,r)
u=1/.0254
put("TESSERA",[(60.6*u,y*u,0,0,0) for y in(83.2,83)],60); put("HAT v0.3",[(60.6*u,y*u,0,0,0) for y in(81,80.8)],55)
put("DRAFT",[(60.6*u,79*u,0,0,0)],45)
hide=[r for r in PL if not any(o['ref']==r and o['text']==r for o in out)]
json.dump(dict(texts=[o for o in out if o['text']!=o['ref']],refs=[o for o in out if o['text']==o['ref']],hide=hide),open('silk.json','w'))
print(len(out),'texts placed; no room for:',lost)
