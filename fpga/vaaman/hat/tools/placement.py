# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""PCB placement, HAT v0.3, seen from the top. Written in mm in the Vaaman's own axes (origin = its bottom left corner), PL is in mil.
The HAT lies over the Vaaman: socket J1 on the underside, M2.5 screws through the Vaaman's four holes, Pico turned 90 degrees (USB left)."""
from circuit import SR,FPGA
MM=1/0.0254; Y0=0.0
SIZE=85.0
# notch bottom left: voltage jumpers J18/J19. Right side: USB3, Ethernet and USB2 jacks stand 13.5 to 16.3 mm high.
OUT_MM=[(6.6,0),(63.0,0),(63.0,21.1),(67,21.1),(67,58),(85,58),(85,85),(0,85),(0,19.6),(6.6,19.6)]
OUTLINE=[(round(x*MM,1),round(y*MM,1)) for x,y in OUT_MM]
W=H=round(SIZE*MM,1)
HOLES={'H1':(3.5,71.5),'H2':(61.5,71.5),'H3':(3.5,22.5),'H4':(61.5,22.5)}
PL={}
def p(**k):
    for r,(x,y,a) in k.items(): PL[r]=(round(x*MM),round(y*MM),a)     # whole mils: EasyEDA snaps to them
p(J1=(28.9,81.94,0),**{h:(x,y,0) for h,(x,y) in HOLES.items()})
for n,r in SR.items():
    k=next(k for k,v in FPGA.items() if v==n); p(**{r:(4.77+2.54*((k-1)//2),76.6 if k%2 else 72.8,270)})
p(J2=(28.9,67.9,0),D4=(18.6,63.2,0),D5=(23.5,63.2,0),D6=(28.4,63.2,0),D7=(39,63.2,0),D8=(45.4,63.2,0),C12=(6.6,76.6,270),C8=(53,76.6,270))
# Ethernet, right
p(J7=(73.2,67.6,90),D3=(62.4,66.6,0),D2=(62.2,61.3,0),R11=(62.2,58.5,0),C5=(58.7,67.4,0),JP18=(54.4,67.3,90),JP19=(54.4,64.55,90))
p(JP16=(56.4,61.7,90),JP17=(56.4,59.0,90),U4=(57.4,53.6,0),C4=(61.0,55.2,90),JP15=(64.6,54.4,0))
# USB, left
p(J8=(12.6,54.3,270),D1=(18.6,54.4,270),R16=(18.5,58.6,0),R17=(18.5,50.4,0),JP24=(23.2,55.8,90),JP25=(23.2,53.1,90))
# jumper banks in the middle, chips under the Pico
for i,j in enumerate(('JP20','JP21','JP22','JP23')): p(**{j:(33.0,59.3-2.7*i,90)})
for i,j in enumerate(('JP26','JP27','JP28','JP29')): p(**{j:(42.2,59.3-2.7*i,90)})
p(JP1=(42.2,48.5,90),R45=(47.4,48.5,0),JP2=(51.8,56.6,90),JP3=(51.8,53.9,90))
p(A1=(25.7,36,90),U5=(46.4,36,270),C6=(46.4,41.6,0),R12=(41.5,41.6,0),R13=(41.5,39.7,0),U6=(34,36,90),C7=(34,41,0),R18=(34,31.4,0))
p(R42=(26.5,31,0),R43=(26.5,33.2,0),R44=(9.2,31,0))
# right block
p(J3=(65.2,38.3,0),JP4=(57.9,47.9,90),JP5=(57.9,45.2,90),SW1=(57.4,40.2,0),JP41=(57.4,34.7,90),R48=(55.2,32.3,0),C10=(59.8,32.3,0),U8=(57.2,28.2,0))
# front: screw terminals at the edge, transceivers behind them
p(J5=(14.6,4.9,0),J6=(31.4,4.9,0))
p(U1=(9.7,16.0,0),C1=(9.7,20.7,0),R2=(9.7,22.6,0),R1=(9.7,24.5,0),JP8=(13.9,14.6,0),JP9=(16.44,14.6,0),JP30=(18.98,14.6,0))
p(U2=(23.1,16.0,0),C2=(23.1,20.7,0),R4=(23.1,22.6,0),R3=(23.1,24.5,0),JP10=(27.3,14.6,0),JP11=(29.84,14.6,0),JP31=(32.38,14.6,0))
p(U3=(36.6,16.0,0),C3=(36.6,20.7,0),R6=(36.6,22.6,0),R5=(36.6,24.5,0),R7=(43,24.5,0),R8=(47,24.5,0),JP12=(40.8,14.6,0),JP13=(43.34,14.6,0),JP32=(45.88,14.6,0),JP14=(48.42,15.9,0))
for i in range(6): p(**{f'JP{33+i}':(55.6,24.3-2.54*i,90)})
p(J4=(43.8,1.6,90),JP6=(43.8,5.1,90),JP7=(43.8,7.6,90))
p(D9=(51,3.6,0),R47=(51,8,0),JP39=(50.65,10.7,90),R46=(51.3,14.2,90),Q1=(55.85,8.3,0),U7=(58.3,3.7,0),C9=(60.3,7.4,0),JP40=(60.45,9.9,90))
p(D10=(79.6,80.9,0),JP42=(70.6,83.2,90),C11=(70.6,80.8,0),TP1=(3.3,65.6,0),TP2=(68.6,78.6,0),TP3=(51.3,18.4,0))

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
    bx=boxes(fp); R=sorted(bx); EDGE={'J5','J6','J7','J8','A1'}; SMD_UNDER_PICO=lambda r:r[0] in 'RCQ' or r in('U5','U6')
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
