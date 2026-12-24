# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Exact copper check from the .epcb2 file, independent of both EasyEDA's DRC and the skill's box-based one.
Tracks are capsules, vias and round pads circles, other pads rotated rectangles or capsules. Units mil. Pours are not included."""
import json,sys,math,subprocess,os
import numpy as np
prj=sys.argv[1]; LIM=float(sys.argv[2]) if len(sys.argv)>2 else 6.0
recs=[]
for l in open(f'{prj}/pcb/PCB1.epcb2'):
    q=l.rstrip('\n').rstrip('|').split('||')
    if len(q)<2: continue
    try: h=json.loads(q[0]); b=json.loads(q[1]) if q[1] else None
    except Exception: continue
    recs.append((h,b))
start=max(i for i,(h,b) in enumerate(recs) if h['type']=='DOCHEAD' and (b or {}).get('docType')=='PCB')
S=[] # (x1,y1,x2,y2,r,layer,net,name)   layer 0 = all
other={}
for h,b in recs[start:]:
    if not b: continue
    t=h['type']
    if t=='LINE' and b.get('layerId') in(1,2): S.append((b['startX'],b['startY'],b['endX'],b['endY'],b['width']/2,b['layerId'],b.get('netName',''),'track'))
    elif t=='VIA': S.append((b['centerX'],b['centerY'],b['centerX'],b['centerY'],b['viaDiameter']/2,0,b.get('netName',''),'via'))
    elif t=='ARC' and b.get('layerId') in(1,2): other['ARC']=other.get('ARC',0)+1
geo={f['ref']:f for f in json.load(open('geometry.json'))['footprints']}
from circuit import parts; from placement import PL,W,H
from circuit import zig
pins={p['id']:p['pins'] for p in parts}; fp={p['id']:p.get('footprint') for p in parts}
npad=0; TH={'J5','J6','J7','J8','SW1','D9','U7'}   # the library lists their through-hole pads as layer 1
for r,(x,y,a) in PL.items():
    c,s=math.cos(math.radians(a)),math.sin(math.radians(a))
    if isinstance(fp[r],dict) and 'pads' in fp[r]: L=[(str(q[0]),q[1],q[2],q[3],q[4],0,0 if len(q)>5 else 1,'ELLIPSE' if len(q)>5 else 'RECT') for q in fp[r]['pads']]
    else: L=[(str(q['num']),*q['at'],q['width'],q['height'],q.get('angle') or 0,0 if q['layer']==12 or r in TH else 1,q['shape']) for q in geo[r]['pads']]
    for n,u,v,w,h,ang,lay,shape in L:
        X,Y=x+u*c-v*s,y+u*s+v*c; net=pins[r].get(n,''); net='' if net=='NC' else net; npad+=1
        t=math.radians(a+ang); m,k=max(w,h),min(w,h); e=(math.cos(t),math.sin(t)) if w>=h else (-math.sin(t),math.cos(t))
        rr=k/2; half=(m-k)/2                       # capsule; rectangles get extra corner capsules below
        S.append((X-e[0]*half,Y-e[1]*half,X+e[0]*half,Y+e[1]*half,rr,lay,net or f'NC:{r}.{n}',f'{r}.{n}'))
        if shape=='RECT':
            f=(-e[1],e[0]); o=k/2-1
            for sg in(1,-1): cx,cy=X+f[0]*o*sg,Y+f[1]*o*sg; d=m/2-1; S.append((cx-e[0]*d,cy-e[1]*d,cx+e[0]*d,cy+e[1]*d,1,lay,net or f'NC:{r}.{n}',f'{r}.{n}'))
            for sg in(1,-1): cx,cy=X+e[0]*(m/2-1)*sg,Y+e[1]*(m/2-1)*sg; S.append((cx-f[0]*o,cy-f[1]*o,cx+f[0]*o,cy+f[1]*o,1,lay,net or f'NC:{r}.{n}',f'{r}.{n}'))      # short edges
A=np.array([s[:5] for s in S],float); lay=np.array([s[5] for s in S]); nets=np.array([s[6] for s in S]); names=[s[7] for s in S]
def pt(px,py,B):
    dx,dy=B[:,2]-B[:,0],B[:,3]-B[:,1]; L=dx*dx+dy*dy; t=np.clip(((px-B[:,0])*dx+(py-B[:,1])*dy)/np.where(L==0,1,L),0,1)
    return np.hypot(px-B[:,0]-t*dx,py-B[:,1]-t*dy)
def rev(a,B):
    dx,dy=a[2]-a[0],a[3]-a[1]; L=dx*dx+dy*dy or 1; o=[]
    for i in(0,2): t=np.clip(((B[:,i]-a[0])*dx+(B[:,i+1]-a[1])*dy)/L,0,1); o.append(np.hypot(B[:,i]-a[0]-t*dx,B[:,i+1]-a[1]-t*dy))
    return np.minimum(*o)
def cross(a,B):
    o=lambda ax,ay,bx,by,cx,cy:(bx-ax)*(cy-ay)-(by-ay)*(cx-ax)
    return (o(a[0],a[1],a[2],a[3],B[:,0],B[:,1])*o(a[0],a[1],a[2],a[3],B[:,2],B[:,3])<0)&(o(B[:,0],B[:,1],B[:,2],B[:,3],a[0],a[1])*o(B[:,0],B[:,1],B[:,2],B[:,3],a[2],a[3])<0)
par=list(range(len(S)))
def find(i):
    while par[i]!=i: par[i]=par[par[i]]; i=par[i]
    return i
bad=[];mn=99
for i in range(len(S)-1):
    B=A[i+1:]; near=(np.minimum(B[:,0],B[:,2])-B[:,4]<max(A[i,0],A[i,2])+A[i,4]+LIM)&(np.maximum(B[:,0],B[:,2])+B[:,4]>min(A[i,0],A[i,2])-A[i,4]-LIM)&(np.minimum(B[:,1],B[:,3])-B[:,4]<max(A[i,1],A[i,3])+A[i,4]+LIM)&(np.maximum(B[:,1],B[:,3])+B[:,4]>min(A[i,1],A[i,3])-A[i,4]-LIM)
    near&=(lay[i]==0)|(lay[i+1:]==0)|(lay[i]==lay[i+1:]); J=np.nonzero(near)[0]
    if not len(J): continue
    B=B[J]; d=np.minimum(np.minimum(pt(A[i,0],A[i,1],B),pt(A[i,2],A[i,3],B)),rev(A[i],B)); d[cross(A[i],B)]=0; d=d-A[i,4]-B[:,4]
    for j,g in zip(J+i+1,d):
        if nets[i]==nets[j]:
            if g<=0.01: par[find(i)]=find(j)
        elif names[i].split('.')[0]==names[j].split('.')[0] and '.' in names[i]: continue
        else:
            mn=min(mn,g)
            if g<LIM-.01: bad.append((round(g,2),names[i],nets[i],names[j],nets[j],[round(v) for v in A[i,:2]]))
edge=min(min(A[:,0].min(),0)if 0 else (np.minimum(A[:,0],A[:,2])-A[:,4]).min(),(np.minimum(A[:,1],A[:,3])-A[:,4]).min(),W-(np.maximum(A[:,0],A[:,2])+A[:,4]).max(),H-(np.maximum(A[:,1],A[:,3])+A[:,4]).max())
print(f'{len(S)} copper shapes, {npad} pads, other copper {other}; smallest gap between nets {mn:.2f} mil; closest to the edge {edge:.1f} mil')
print('gaps below',LIM,':',len(bad)); [print('  ',b) for b in sorted(bad,key=lambda b:b[0])[:15]]
g={}
for i,n in enumerate(nets):
    if '.' in names[i] and not n.startswith('NC:'): g.setdefault(n,{}).setdefault(find(i),set()).add(names[i])
sp={n:[sorted(v)[:6] for v in q.values()] for n,q in g.items() if len(q)>1}
print('nets in one piece through tracks and vias alone:',len(g)-len(sp),'of',len(g)); [print('  open:',n,len(v),v[:4]) for n,v in sp.items()]
sys.exit(bool(bad) or any(n!='GND' for n in sp))
