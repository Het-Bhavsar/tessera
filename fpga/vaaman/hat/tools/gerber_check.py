# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""DFM and noise check on the exported Gerbers (what the factory gets). Limits: jlcpcb.com/capabilities/pcb-capabilities, read 24 Dec 2026.
usage: gerber_check.py <gerber.zip> <project dir>   (needs shapely; run with a venv that has it)"""
import functools,time,sys,re,json,zipfile,math,collections
from shapely.geometry import Point,LineString,Polygon,box
from shapely.ops import unary_union
from shapely.strtree import STRtree
from shapely import affinity
zp,prj=sys.argv[1:3]; Z=zipfile.ZipFile(zp); txt=lambda e:next(Z.read(n).decode('latin1') for n in Z.namelist() if n.endswith(e))
fails=[];notes=[]
def ok(c,t): print(('PASS ' if c else 'FAIL ')+t); (None if c else fails.append(t))
def gerber(s):                                     # RS-274X subset used by EasyEDA; returns [(shape, dark, width or None)]
    unit=25.4 if '%MOIN*%' in s else 1; m=re.search(r'%FSLAX(\d)(\d)Y',s); div=10**int(m.group(2)); mac={}; ap={}; out=[]; x=y=0; cur=None; dark=True; reg=None; mode=1
    for b in re.findall(r'%AM(.*?)%',s,re.S): n,*p=[q.strip() for q in b.strip().split('*') if q.strip()]; mac[n]=p
    for n,k,a in re.findall(r'%ADD(\d+)([A-Za-z_][\w.$-]*),?([^*%]*)\*%',s): ap[int(n)]=(k,[float(v) for v in a.split('X') if v])
    def ev(e,v): return float(eval(re.sub(r'\$(\d+)',lambda q:str(v[int(q.group(1))-1]),e).replace('x','*').replace('X','*'),{'__builtins__':{}}))
    def shape(d):
        k,v=ap[d]
        if k=='C': return Point(0,0).buffer(v[0]/2*unit,12)
        if k=='R': return box(-v[0]/2*unit,-v[1]/2*unit,v[0]/2*unit,v[1]/2*unit)
        if k=='O':
            w,h=v[0]*unit,v[1]*unit; r=min(w,h)/2; return LineString([(-(w/2-r),-(h/2-r)),(w/2-r,h/2-r)]).buffer(r,12) if w!=h else Point(0,0).buffer(r,12)
        g=[]
        for p in mac[k]:
            if p[0]=='0' or '=' in p: continue
            q=[ev(e,v) for e in p.split(',')]; c=int(q[0])
            if c==1: s_=Point(q[3]*unit,q[4]*unit).buffer(q[2]/2*unit,12)
            elif c==20: s_=LineString([(q[3]*unit,q[4]*unit),(q[5]*unit,q[6]*unit)]).buffer(q[2]/2*unit,cap_style=2)
            elif c==21: s_=box((q[4]-q[2]/2)*unit,(q[5]-q[3]/2)*unit,(q[4]+q[2]/2)*unit,(q[5]+q[3]/2)*unit)
            elif c==4: s_=Polygon([(q[i]*unit,q[i+1]*unit) for i in range(3,3+2*int(q[2])+2,2)])
            else: raise ValueError('macro '+p)
            rot={1:5,20:7,21:6,4:len(q)-1}[c]
            if rot<len(q) and q[rot]: s_=affinity.rotate(s_,q[rot],origin=(0,0))
            g.append(s_.buffer(0))
        return unary_union(g)
    cache={}
    body=re.sub(r'%(AM|ADD).*?%','',s,flags=re.S)
    for t in re.findall(r'%[^%]*%|[^*%\s][^*%]*\*',body):
        if t[0]=='%':
            if t.startswith('%LP'): dark=t[3]=='D'
            continue
        t=t[:-1]
        if t.startswith('G04'): continue
        for g in re.findall(r'G(\d+)',t):
            g=int(g)
            if g in(1,2,3): mode=g
            elif g==36: reg=[]
            elif g==37:
                for r in reg:
                    if len(r)>3: out.append((Polygon(r).buffer(0),dark,None))
                reg=None
        q=re.fullmatch(r'(?:G54)?D(\d+)',t)
        if q and int(q.group(1))>=10: cur=int(q.group(1)); continue
        c=dict(re.findall(r'([XYIJ])([-+]?\d+)',t)); d=re.search(r'D0?([123])$',t)
        if not c and not d: continue
        nx=int(c['X'])/div*unit if 'X' in c else x; ny=int(c['Y'])/div*unit if 'Y' in c else y; d=int(d.group(1)) if d else 1
        if d==1:
            if mode==1: pts=[(x,y),(nx,ny)]
            else:
                cx,cy=x+int(c.get('I',0))/div*unit,y+int(c.get('J',0))/div*unit; r=math.hypot(x-cx,y-cy); a=math.atan2(y-cy,x-cx); e=math.atan2(ny-cy,nx-cx)
                if mode==2 and e>=a-1e-9: e-=2*math.pi
                if mode==3 and e<=a+1e-9: e+=2*math.pi
                n=max(2,int(abs(e-a)/math.radians(6))+1); pts=[(cx+r*math.cos(a+(e-a)*i/n),cy+r*math.sin(a+(e-a)*i/n)) for i in range(n)]+[(nx,ny)]
            if reg is not None: (reg.append(list(pts)) if not reg else reg[-1].extend(pts[1:]))
            else: w=ap[cur][1][0]*unit; out.append(((LineString(pts) if (x,y)!=(nx,ny) else Point(x,y)).buffer(w/2,8),dark,w))
        elif d==2 and reg is not None: reg.append([(nx,ny)])
        elif d==3:
            if cur not in cache: cache[cur]=shape(cur)
            out.append((affinity.translate(cache[cur],nx,ny),dark,None))
        x,y=nx,ny
    return out
def merge(o):
    acc=None; run=[]; pol=True
    for g,d,_ in o+[(None,None,None)]:
        if d!=pol:
            u=unary_union(run) if run else None
            if u is not None: acc=u if acc is None else (acc.union(u) if pol else acc.difference(u))
            run=[];pol=d
        if g is not None: run.append(g)
    return acc
def polys(g): return [p for p in getattr(g,'geoms',[g]) if p.area>1e-6]
def opened(c):                                     # what disappears when copper narrower than 0.127 mm is removed
    lost=[]
    for q in polys(c):
        for r,n,t in((.0635,3,0),(.0637,4,.0004),(.0632,5,.0008),(.064,2,.0015)):
            try: w=(q.simplify(t) if t else q).buffer(0); lost.append(q.difference(w.buffer(-r,n).buffer(r+.003+t,n))); break
            except shapely.errors.GEOSException: pass
        else: raise SystemExit(f'narrow-copper check could not run at {q.bounds}')
    return unary_union(lost)
def drill(e):
    s=txt(e); u=1 if 'METRIC' in s else 25.4; T={int(a):float(b)*u for a,b in re.findall(r'^T(\d+).*?C([\d.]+)',s,re.M)}; t=None; L=[]
    for l in s.split('\n'):
        q=re.match(r'T(\d+)\s*$',l.strip())
        if q: t=int(q.group(1))
        q=re.match(r'X([-\d.]+)Y([-\d.]+)(?:G85X([-\d.]+)Y([-\d.]+))?',l)
        if q and t in T: L.append((float(q.group(1))*u,float(q.group(2))*u,T[t],bool(q.group(3))))
    return L
def names():
    S=[];start=False
    for l in open(f'{prj}/pcb/PCB1.epcb2'):
        q=l.rstrip('\n').rstrip('|').split('||')
        if len(q)<2 or not q[1]: continue
        try: h=json.loads(q[0]); b=json.loads(q[1])
        except Exception: continue
        if h['type']=='DOCHEAD': start=b.get('docType')=='PCB'
        if start and h['type']=='LINE' and b.get('layerId') in(1,2) and b.get('netName'): S.append((b['netName'],b['layerId'],b['width']*.0254,LineString([(b['startX']*.0254,b['startY']*.0254),(b['endX']*.0254,b['endY']*.0254)])))
        if start and h['type']=='VIA': S.append((b['netName'],0,b['viaDiameter']*.0254,Point(b['centerX']*.0254,b['centerY']*.0254)))
    return S
import shapely
class Tiles:                                       # big polygon cut into 4 mm tiles, so that local questions stay local
    def __init__(self,g,n=4.0):
        x0,y0,x1,y1=g.bounds; self.t=[]
        P=polys(g); T=STRtree(P)
        for i in range(int((x1-x0)/n)+1):
            for j in range(int((y1-y0)/n)+1):
                b=box(x0+i*n,y0+j*n,x0+i*n+n,y0+j*n+n)
                for k in T.query(b,predicate='intersects'):
                    c=shapely.clip_by_rect(P[k],*b.bounds)
                    if not c.is_empty: self.t.append(c)
        self.T=STRtree(self.t)
    def near(self,g): return unary_union([self.t[k] for k in self.T.query(g)])
    def inside(self,g): return self.near(g).buffer(3e-4).contains(g)
    def length(self,g): return sum(g.intersection(self.t[k]).length for k in self.T.query(g,predicate='intersects'))
raw={k:gerber(txt(e)) for k,e in(('top','.GTL'),('bot','.GBL'),('mt','.GTS'),('mb','.GBS'),('st','.GTO'),('sb','.GBO'),('pt','.GTP'),('edge','.GKO'))}
_t=time.time(); _p=print
def print(*a): _p(*a,flush=True); _p(f'[{time.time()-_t:.0f}s]',a[0][:30] if isinstance(a[0],str) else '',file=sys.stderr,flush=True)
C={k:shapely.set_precision(merge(raw[k]),1e-4) for k in('top','bot')}; via=drill('Through_Via.DRL'); pth=drill('PTH_Through.DRL'); vs={(round(a,3),round(b,3)) for a,b,*_ in via}
th=[h for h in pth if (round(h[0],3),round(h[1],3)) not in vs]; npth=drill('NPTH_Through.DRL')
import myroute
S=names(); GP={k:[g for n,l,_,g in S if n=='GND' and l in(0,q)] for k,q in(('top',1),('bot',2))}
eb=unary_union([g for g,_,_ in raw['edge']]); x0,y0,x1,y1=eb.bounds; w=raw['edge'][0][2] or 0; x0+=w/2;y0+=w/2;x1-=w/2;y1-=w/2; from placement import OUTLINE
edge=Polygon([(x*.0254,y*.0254) for x,y in OUTLINE]); lines=eb.buffer(-w/2+.001) if w else eb
ok(eb.buffer(.02).contains(edge.exterior) and edge.exterior.buffer(w/2+.05).contains(eb),f'outline in the Gerbers equals the design ({len(OUTLINE)} corners)')
for r_,n_,net_,X_,Y_,m_,k_,e_,th_,_q in myroute.pads():
    if net_=='GND': GP['top'].append(Point(X_*.0254,Y_*.0254)); (GP['bot'].append(Point(X_*.0254,Y_*.0254)) if th_ else None)
tile={k:Tiles(C[k]) for k in('top','bot')}
print(f'board {x1-x0:.2f} x {y1-y0:.2f} mm, {len(via)} vias, {len(th)} plated part holes, {len(npth)} unplated')
ok(x1-x0<=100 and y1-y0<=100,'board within 100 x 100 mm')
for k in('top','bot'):
    P=polys(C[k]); T=STRtree(P); gi={j for g in GP[k] for j in T.query(g,predicate='intersects')}; mn=9;at=None;slit=[]
    for i in range(int((x1-x0)/4)+1):              # tile by tile; ground against ground is counted apart
        for j in range(int((y1-y0)/4)+1):
            b=(x0+4*i-.3,y0+4*j-.3,x0+4*i+4.3,y0+4*j+4.3); Q=[(q,shapely.clip_by_rect(P[q],*b)) for q in T.query(box(*b))]; Q=[q for q in Q if not q[1].is_empty]
            for a in range(len(Q)):
                for c in range(a):
                    d=Q[a][1].distance(Q[c][1])
                    if d<.127 and Q[a][0] in gi and Q[c][0] in gi: slit.append((round(d,3),*[round(v,2) for v in shapely.shortest_line(Q[a][1],Q[c][1]).coords[0]]))
                    elif d<mn and not(Q[a][0] in gi and Q[c][0] in gi): mn=d; at=shapely.shortest_line(Q[a][1],Q[c][1]).centroid if d>0 else Q[a][1].intersection(Q[c][1]).centroid
    ok(mn>=.127,f'{k}: smallest gap between different nets {mn:.3f} mm (limit 0.10, target 0.127) near {at.x:.1f},{at.y:.1f}')
    ok(not slit,f'{k}: slits under 0.127 mm between ground pieces: {len(slit)} {slit[:4]}')
    thin=[]
    for i in range(int((x1-x0)/5)+1):
        for j in range(int((y1-y0)/5)+1):
            c=tile[k].near(box(x0+5*i-1,y0+5*j-1,x0+5*i+6,y0+5*j+6)); c=shapely.set_precision(shapely.clip_by_rect(c,x0+5*i-1,y0+5*j-1,x0+5*i+6,y0+5*j+6),1e-4)
            q=opened(c); thin+=[t for t in polys(shapely.clip_by_rect(q,x0+5*i,y0+5*j,x0+5*i+5,y0+5*j+5)) if t.area>.004]
    ok(not thin,f'{k}: copper narrower than 0.127 mm: {len(thin)} places {[(round(q.centroid.x,1),round(q.centroid.y,1),round(q.area,3)) for q in thin[:4]]}')
    g=C[k].distance(edge.exterior); ok(g>=.2 and edge.contains(C[k]),f'{k}: copper to board edge {g:.2f} mm (limit 0.2)')
    for nm,H,lim in(('via',via,.125),('part hole',th,.2)):
        r=min((max((t for near_ in [tile[k].near(Point(x,y).buffer(d/2+.6)).buffer(3e-4)] for t in(.1,.125,.15,.175,.2,.225,.25,.3,.4) if near_.contains(Point(x,y).buffer(d/2+t-.009,12))),default=0),x,y) for x,y,d,_ in H); ok(r[0]>=lim,f'{k}: smallest {nm} ring >= {r[0]} mm (limit {lim}) at {r[1]:.1f},{r[2]:.1f}')
    for x,y,d,_ in npth: ok(C[k].distance(Point(x,y))-d/2>=.2,f'{k}: unplated hole {d:.2f} mm to copper {C[k].distance(Point(x,y))-d/2:.2f} mm')
AH=pth+npth; T=STRtree([Point(h[0],h[1]) for h in AH]); mv=mp=9
for i,h in enumerate(AH):
    for j in T.query(Point(h[0],h[1]).buffer(3)):
        if j>i:
            g=math.hypot(h[0]-AH[j][0],h[1]-AH[j][1])-(h[2]+AH[j][2])/2; both=all((round(q[0],3),round(q[1],3)) not in vs for q in(h,AH[j]))
            if both: mp=min(mp,g)
            else: mv=min(mv,g)
ok(mv>=.2,f'hole to hole with vias {mv:.2f} mm (limit 0.2)'); ok(mp>=.45,f'part hole to part hole {mp:.2f} mm (limit 0.45)')
ds=sorted({round(h[2],2) for h in AH}); ok(min(ds)>=.3,f'drill sizes {ds}')
M={k:merge(raw[k]) for k in('mt','mb')}
for m,k in(('mt','top'),('mb','bot')):
    P=polys(M[m]); T=STRtree(P); mn=9; ex=0; at=None
    for i,p in enumerate(P):
        for j in T.query(p.buffer(.3)):
            if j>i and p.distance(P[j])<mn: mn=p.distance(P[j]); at=p.centroid
    ok(mn>=.1,f'{m}: smallest mask bridge {mn:.3f} mm (limit 0.10)'+(f' at {at.x:.1f},{at.y:.1f}' if at else ''))
    I=polys(C[k]); T=STRtree(I)
    for p in P: ex+=sum(I[j].intersection(p).area>1e-4 for j in T.query(p))>1
    ok(ex==0,f'{m}: openings that expose two separate coppers: {ex}')
    hv=sum(M[m].contains(Point(x,y)) for x,y,*_ in via); ok(hv==0,f'{m}: vias not covered by mask: {hv}')
sk=merge(raw['st']); thin=[w for _,d,w in raw['st'] if w and w<.149]; ok(not thin,f'silkscreen lines under 0.15 mm: {len(thin)} (smallest {min([w for _,_,w in raw["st"] if w]):.3f})')
hit=[q for q in polys(sk.intersection(M['mt'])) if q.area>.005]; ok(not hit,f'silkscreen on solder openings: {len(hit)} places {[(round(q.centroid.x,1),round(q.centroid.y,1)) for q in hit[:6]]}')
# text height from the project
H=[]
for l in open(f'{prj}/pcb/PCB1.epcb2'):
    if '"type":"STRING"' in l or ('"type":"ATTR"' in l and '"valueVisible":true' in l):
        q=l.rstrip('\n').rstrip('|').split('||')
        if len(q)>1 and q[1]: b=json.loads(q[1]); (H.append((b.get('fontSize'),b.get('text') or b.get('value'))) if b.get('layerId') in(3,4) else None)
H=[h for h in H if h[0]]; ok(min(H)[0]>=39,f'smallest text height {min(H)[0]} mil (limit 40), {sum(h[0]<39 for h in H)} too small')
# ---- noise
print('--- noise'); gnd={}
for k in('top','bot'):
    P=polys(C[k]); T=STRtree(P); pts=[p for n,l,_,p in S if n=='GND' and l==0]; idx={j for p in pts for j in T.query(p,predicate='intersects')}; gnd[k]=unary_union([P[j] for j in idx])
    big=max(polys(gnd[k]),key=lambda p:p.area); print(f'{k}: ground covers {100*gnd[k].area/edge.area:.0f} % of the board, largest piece {100*big.area/edge.area:.0f} %, {len(polys(gnd[k]))} pieces'); gnd[k+'big']=big
gt={k:Tiles(gnd[k]) for k in('top','bot')}
par_={}
def fd(a):
    while par_.setdefault(a,a)!=a: a=par_[a]
    return a
from placement import PL; import myroute
gp=[]                                               # ground pieces of both layers joined by vias and plated holes
for k in('top','bot'):
    for i,p in enumerate(polys(C[k])): gp.append((k,i,p))
import numpy as np
LI={k:np.array([i for q,i,_ in gp if q==k]) for k in('top','bot')}
TT={k:STRtree([p for q,_,p in gp if q==k]) for k in('top','bot')}
for x,y,*_ in via+th:
    ids=[(k,int(i)) for k in('top','bot') for i in LI[k][TT[k].query(Point(x,y).buffer(.02+_[0]/2),predicate='intersects')]]
    for a in ids[1:]: par_[fd(ids[0])]=fd(a)
tot_=collections.Counter()
for k,i,p in gp: tot_[fd((k,i))]+=p.area
main=tot_.most_common(1)[0][0]; loose=[]
for r,n,net,X,Y,m,w_,e,isth,_s in myroute.pads():
    if net!='GND': continue
    ids=TT['top'].query(Point(X*.0254,Y*.0254).buffer(w_*.0254/2+.02),predicate='intersects')
    if not any(fd(('top',i))==main for i in ids): loose.append(f'{r}.{n}')
ok(not loose,f'every ground pad reaches the common ground: not connected {loose}')
fl=[(k,round(p.area,2),round(p.centroid.x,1),round(p.centroid.y,1)) for k,i,p in gp if i in {j for g in GP[k] for j in TT[k].query(g,predicate='intersects')} and fd((k,i))!=main]; ok(not fl,f'floating ground copper: {fl[:5]}')
L=collections.defaultdict(float);U=collections.defaultdict(float);V=collections.Counter()
for n,l,w_,g in S:
    if n in('GND',): continue
    if l==0: V[n]+=1; continue
    L[n]+=g.length; U[n]+=g.length-gt['bot' if l==1 else 'top'].length(g)
tot=sum(L.values()); print(f'signal and supply tracks {tot/1000:.2f} m, {sum(V.values())} vias, {100*sum(U.values())/tot:.1f} % of the length has no ground on the other side')
print(f'on the bottom layer: {100*sum(g.length for n,l,_,g in S if l==2 and n!="GND")/tot:.0f} % of the length')
FAST=['HOST_SCK','P_SCK','HOST_CS_N','P_CS_N','HOST_MOSI','P_MOSI','HOST_MISO','UO1','UO2','UO3','UIO0','UIO1','UIO4','UIO5','ETH_TC','ETH_P1','ETH_P2','ETH_P3','ETH_P6','USB_DM','USB_DP','RCV_RO','UI4','FPGA_RST_N']
BUF={}
for n,q,w_,g in S:
    if q: BUF.setdefault((n,q),[]).append(g.buffer(w_/2+.35,4))
BUF={k:unary_union(v) for k,v in BUF.items()}
def par(a,b,gap=.35):                               # length of a that runs within `gap` mm (edge to edge) of b, same layer
    t=0
    for l in(1,2):
        if (b,l) in BUF: t+=sum(g.buffer(w_/2,2).intersection(BUF[b,l]).area/w_ for n,q,w_,g in S if n==a and q==l and g.distance(BUF[b,l])<w_)
    return t
al=[n for n in L if n not in('3V3',)]
near={n:unary_union([g for q,l,_,g in S if q==n and l]) for n in al}
for n in FAST:
    if not L[n]: continue
    ns=sorted(((par(n,m),m) for m in al if m!=n and near[m].distance(near[n])<1),reverse=True)[:2]
    print(f'  {n:11} {L[n]:5.0f} mm {V[n]:3} vias  no ground under {100*U[n]/L[n]:3.0f} %   longest neighbour {ns[0][1]} {ns[0][0]:.0f} mm' if ns else f'  {n:11} {L[n]:5.0f} mm {V[n]:3} vias  no ground under {100*U[n]/L[n]:3.0f} %')
print('DFM:',f'{len(fails)} FAILED' if fails else 'ALL PASS')
