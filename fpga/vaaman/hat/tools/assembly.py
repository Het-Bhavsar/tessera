# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Simple 3D picture of HAT v0.4 on the Vaaman, and a collision check: HAT parts against the Vaaman's boxes. Boxes only, no detail."""
import json,sys,numpy as np,pyvista as pv
from placement import PL,OUT_MM,HOLES,boxes,geometry
Z=11.04; T=1.6; top=Z+T; bx=boxes(geometry()); out=sys.argv[1]
it=json.load(open('vaaman-parts.json'))   # name, [xmin,ymin,zmin,xmax,ymax,zmax], from Vicharak's STEP file
VP=[(n,b) for n,b in it if 'Free-Models' not in n and b[3]-b[0]<80]
p=pv.Plotter(off_screen=True,window_size=(1700,1150),lighting='three lights'); p.set_background('white',top=(.86,.9,.95))
box=lambda b,c,**k:p.add_mesh(pv.Box(bounds=(b[0],b[3],b[1],b[4],b[2],b[5])),color=c,**k)
box((0,0,-1.64,85,85,0),(.03,.03,.04))
for n,b in VP: box(b,(.7,.7,.72) if b[5]>9 else (.25,.25,.28))
from shapely.geometry import Polygon,Point; import shapely
poly=Polygon(OUT_MM)
for h,(x,y) in HOLES.items(): poly=poly.difference(Point(x,y).buffer(1.5))
import trimesh; m=trimesh.creation.extrude_polygon(poly,T); m.apply_translation((0,0,Z)); p.add_mesh(pv.wrap(m),color=(.05,.38,.2))
H={'J7':13.4,'J8':11,'J5':10,'J6':10,'D9':8.6,'U7':7,'SW1':7.3,'U8':7.6,'D10':1.6}
for r,b in bx.items():
    if r in HOLES: x,y=HOLES[r]; p.add_mesh(pv.Cylinder(center=(x,y,Z/2),direction=(0,0,1),radius=2.5,height=Z),color=(.95,.45,.1)); p.add_mesh(pv.Cylinder(center=(x,y,top+.9),direction=(0,0,1),radius=2.25,height=1.8),color=(.6,.6,.62)); continue
    if r=='J1': box((b[0],b[1],2.54,b[2],b[3],Z),(.05,.05,.05)); continue
    if r=='A1':
        y=(b[1]+b[3])/2
        for s in(-1,1): box((b[0],y+s*8.89-1.27,top,b[2],y+s*8.89+1.27,top+11),(.05,.05,.05))
        box((b[0],b[1],top+11,b[2],b[3],top+12),(.02,.45,.15)); box((b[0]-1.3,y-3.75,top+12,b[0]+4,y+3.75,top+14.6),(.75,.75,.78)); box((b[0]+22,y-3.5,top+12,b[0]+29,y+3.5,top+12.9),(.05,.05,.05)); continue
    h=H.get(r, 8.6 if r[0]=='J' else 1.75 if r[0]=='U' else 6 if r[:2]=='TP' else 1.0)
    c={'J7':(.75,.75,.78),'J8':(.75,.75,.78),'J5':(.1,.6,.3),'J6':(.1,.6,.3),'D9':(.9,.9,.95),'D10':(.95,.95,.9)}.get(r,(.08,.08,.09))
    if r[0]=='J' and r not in H:                      # pin header: 2.54 mm base and pins
        box((b[0],b[1],top,b[2],b[3],top+2.54),c); import myroute
        for q in myroute.pads():
            if q[0]==r: X,Y=q[3]*.0254,q[4]*.0254; box((X-.32,Y-.32,top,X+.32,Y+.32,top+8.6),(.85,.65,.25))
    else: box((b[0],b[1],top,b[2],b[3],top+h),c)
hit=0
for n,b in VP:                                       # every Vaaman part against board, solder tails region is checked in placement.py
    if b[5]>Z and poly.intersects(shapely.box(b[0],b[1],b[3],b[4])): hit+=1; print('HIT board',n)
    for r,q in bx.items():
        if r not in HOLES and r!='J1' and b[5]>top and b[0]<q[2] and q[0]<b[3] and b[1]<q[3] and q[1]<b[4]: hit+=1; print('HIT part',r,n)
print('assembly collisions:',hit)
for n,cam in(('front',((190,-110,120),(42,42,6),(0,0,1))),('top',((42.5,42.5,400),(42.5,42.5,0),(0,1,0)))):
    p.camera_position=cam; p.reset_camera(); p.camera.zoom(1.35); p.screenshot(f'{out}-{n}.png')
