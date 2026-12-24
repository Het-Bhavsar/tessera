# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""PCB placement, HAT v0.4, seen from the top. Written in mm in the Vaaman's own axes (origin = its bottom left corner), PL is in mil.
The HAT lies over the Vaaman and stays inside its 85 x 85 mm outline: socket J1 on the underside, M2.5 screws through the Vaaman's four holes."""
import math
from circuit import SR,FPGA
MM=1/0.0254; Y0=0.0
SIZE=85.0
# Cut-outs: voltage jumpers J18/J19 (bottom left); USB3, Ethernet and USB2 jacks, 13.5 to 16.3 mm high (right). Outer corners round like the Vaaman's.
def arc(cx,cy,a,r=3.5): return [(round(cx+r*math.cos(math.radians(a+t)),3),round(cy+r*math.sin(math.radians(a+t)),3)) for t in range(0,91,15)]
OUT_MM=[(6.6,0),*arc(81.5,3.5,270),(85,12.7),(63,12.7),(63,21.1),(67,21.1),(67,39.3),(71.1,39.3),(71.1,57.5),(85,57.5),*arc(81.5,81.5,0),*arc(3.5,81.5,90),(0,19.6),(6.6,19.6)]
OUTLINE=[(round(x*MM,1),round(y*MM,1)) for x,y in OUT_MM]
W=H=round(SIZE*MM,1)
HOLES={'H1':(3.5,71.5),'H2':(61.5,71.5),'H3':(3.5,22.5),'H4':(61.5,22.5)}
PL={}
def p(**k):
    for r,(x,y,a) in k.items(): PL[r]=(round(x*MM),round(y*MM),a)     # whole mils: EasyEDA snaps to them
p(J1=(28.9,81.94,0),**{h:(x,y,0) for h,(x,y) in HOLES.items()})
for n,r in SR.items():
    k=next(k for k,v in FPGA.items() if v==n); p(**{r:(4.77+2.54*((k-1)//2),76.6 if k%2 else 72.8,270)})
p(C12=(6.6,76.6,270),C8=(53,76.6,270))
for r,x in (('R59',14.93),('R60',17.47),('R61',20.01),('R62',22.55),('R58',40.33)): p(**{r:(x,68.9,270)})     # 100k pull-ups of UI3-UI7
# front edge: expansion header in line with the FPGA header, its ESD arrays behind it, analyzer header beside it
p(J2=(28.9,2.9,0),D4=(18.6,8.2,0),D5=(23.5,8.2,0),D6=(28.4,8.2,0),D7=(39,8.2,0),D8=(45.4,8.2,0),J3=(63.2,1.6,90))
# Pico with its small parts between the two pin rows, each next to its pin
p(A1=(25.7,36,90))
px=lambda k:1.57+2.54*((k-1) if k<21 else (40-k))
for r,k in dict(R50=1,R51=2,R44=4,R67=5,R68=6,R69=7,R42=14,R43=15,R66=16,R52=19,R53=20).items(): p(**{r:(px(k),30.8,270)})
for r,k in dict(R12=21,R13=22,R54=24,R55=25,R45=26,R56=27,R57=29,R65=31,R63=34,R64=35,C13=36).items(): p(**{r:(px(k),41.2,270)})
p(U5=(46.4,36,270),C6=(41,36,270))
# Ethernet, right
p(J7=(73.2,67.6,90),D3=(62.4,66.6,0),D2=(62.2,61.3,0),R11=(62.2,58.5,0),C5=(57.5,67.4,0),U4=(55.6,61.3,270),C4=(55.6,57,0))
# USB, left; flash in the middle
p(J8=(13.1,54.3,270),D1=(19.4,54.4,270),R17=(19.4,50.3,0),U12=(25.7,54.4,270),R16=(25.7,58.8,0),C17=(25.7,50,0),U6=(33.5,57.8,0),C7=(33.5,51.6,0),R18=(38.3,57.8,270))
# RS-485, loopback and infrared switch, CAN
p(U3=(13,17,0),C3=(13,22.3,0),R6=(19,14.4,0),R7=(19,16.6,0),R8=(19,18.8,0),R5=(19,21,0),U9=(25,17,0),C18=(25,22.3,0))
p(U10=(34.5,17,0),C15=(34.5,22.3,0),U2=(43.8,17,0),C2=(43.8,22.3,0),R3=(48.9,14.4,0),R1=(48.9,16.6,0),U1=(54,17,0),C1=(54,22.3,0))
p(U11=(57.5,38,0),C16=(57.5,43.6,0),U13=(54.6,9.6,0),C14=(59.2,9.6,270))
# 1-Wire, reset button, infrared, RGB LED
p(U8=(45.3,56.2,0),C10=(45.3,52.8,0),R48=(45.3,60.3,0),SW1=(65.9,51,0))
p(U7=(64.9,9.5,0),C9=(60.5,4.9,0),R47=(65.5,4.6,0),D9=(71.9,8.6,0),R46=(60.3,13.2,0),R70=(60.3,15.2,0),Q1=(60.2,18,0),D10=(31.2,67.6,0),C11=(37.7,67.6,270))
p(TP1=(3.3,65.6,0),TP2=(68.6,79.6,0),TP3=(52.6,48.5,0))

# two-pin parts turned by 180 degrees where that shortens the connections (flip.py)
import json,os
if os.path.exists('flip.json'):
    for r in json.load(open('flip.json')): x,y,a=PL[r]; PL[r]=(x,y,(a+180)%360)

# ---- checks
UNDER=11.04; TAIL=2.0                 # underside of the HAT, solder tails below it (8.5 mm socket on a 2.54 mm header base)
SMD_OK=0.5
def boxes(fp):
    box={}
    for r,(x,y,a) in PL.items():
        b=fp[r]['bbox']; c,s={0:(1,0),90:(0,1),180:(-1,0),270:(0,-1)}[a]
        q=[(u*c-v*s,u*s+v*c) for u in(b['x1'],b['x2']) for v in(b['y1'],b['y2'])]
        box[r]=tuple(v*.0254 for v in(x+min(t[0] for t in q),y+min(t[1] for t in q),x+max(t[0] for t in q),y+max(t[1] for t in q)))
    return box
def geometry():
    import json
    fp={f['ref']:f for f in json.load(open('geometry.json'))['footprints']}
    for k in range(1,5): fp[f'H{k}']=dict(bbox=dict(x1=-105,y1=-105,x2=105,y2=105))
    return fp
if __name__=='__main__':
    import json,sys
    from shapely.geometry import box as B,Polygon,Point
    import myroute
    fp=geometry(); bad=0; poly=Polygon(OUT_MM)
    if set(fp)^set(PL): bad+=1; print('missing',set(fp)-set(PL),'extra',set(PL)-set(fp))
    bx=boxes(fp); R=sorted(bx); EDGE={'J7','A1'}; SMD_UNDER_PICO=lambda r:r[0] in 'RCQ' or r in('U5','U6')
    shp={r:(Point(HOLES[r]).buffer(2.75) if r in HOLES else B(*bx[r])) for r in R}
    for i,a in enumerate(R):
        o=(Point(HOLES[a]).buffer(1.9) if a in HOLES else shp[a]).difference(poly).area
        if o>.05: print('outside' if a not in EDGE else 'over the edge (connector)',a,[round(v,1) for v in bx[a]]); bad+=a not in EDGE
        for b in R[i+1:]:
            if shp[a].intersection(shp[b]).area>.01:
                if 'A1' in(a,b) and SMD_UNDER_PICO(b if a=='A1' else a): 
                    q=bx[b if a=='A1' else a]; y=PL['A1'][1]*.0254
                    if q[1]>y-7.9 and q[3]<y+7.9: continue
                bad+=1; print('overlap',a,b)
    it=json.load(open('vaaman-parts.json'))   # name, [xmin,ymin,zmin,xmax,ymax,zmax], from Vicharak's STEP file
    T=[(n,b) for n,b in it if b[5]>1 and 'Free-Models' not in n]; worst=99
    for n,b in T:
        g=UNDER-b[5]; v=B(b[0],b[1],b[3],b[4])
        if poly.intersects(v): worst=min(worst,g)
        if g<.5 and poly.distance(v)<.6: bad+=1; print('HAT board hits',n,round(poly.distance(v),2))
    print('smallest height gap between HAT board and a Vaaman part below it: %.2f mm'%worst)
    for r,n,net,X,Y,m,k,e,th,s in myroute.pads():
        if th and r!='J1' and r[0]!='H':
            for nn,b in T:
                if UNDER-TAIL-b[5]<.5 and B(b[0],b[1],b[3],b[4]).distance(Point(X*.0254,Y*.0254))<1.2: bad+=1; print('solder tail over a tall part',r,n,nn)
    x,y,_=PL['J1']; q=lambda k:(round((x-950+100*((k-1)//2))*.0254,2),round((y+(-50 if k%2 else 50))*.0254,2))
    for k,w in {1:(4.77,80.67),2:(4.77,83.21),39:(53.03,80.67),40:(53.03,83.21)}.items():
        if max(abs(q(k)[0]-w[0]),abs(q(k)[1]-w[1]))>.05: bad+=1; print('pin',k,'off',q(k),w)
    print('PLACEMENT',('FAILED %d'%bad) if bad else 'PASS','| area %.0f mm2'%poly.area)
    import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
    f,ax=plt.subplots(figsize=(13,13)); ax.fill(*zip(*OUT_MM),fc='#dfeee3',ec='k')
    for r,b in bx.items(): ax.add_patch(plt.Rectangle(b[:2],b[2]-b[0],b[3]-b[1],fill=r!='A1',fc='#9bb8d8',ec='#234',alpha=.7)); ax.text((b[0]+b[2])/2,(b[1]+b[3])/2,r,ha='center',va='center',fontsize=7)
    for n,b in T:
        if b[5]>8: ax.add_patch(plt.Rectangle(b[:2],b[3]-b[0],b[4]-b[1],fill=False,ec='r',ls='--'))
    ax.set_aspect('equal'); ax.set_xlim(-3,92); ax.set_ylim(-3,88); f.tight_layout(); f.savefig('out/placement.png',dpi=85)
