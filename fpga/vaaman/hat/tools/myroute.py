# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Routes the board with router and appends tracks and vias to a copy of the placed project. usage: myroute.py [out project]"""
import json,math,subprocess,sys,collections,shutil,secrets,re
from circuit import parts; from placement import PL,W,H,OUTLINE
TH={'J7','J8','SW1','D9','U7'}
NPTH={'J7':[(-225.0,-79.0,65),(225.0,-79.0,65)]}      # unplated pegs, footprint coordinates, radius (checked against the drill file)
geo={f['ref']:f for f in json.load(open('geometry.json'))['footprints']}
pins={p['id']:p['pins'] for p in parts}; fpt={p['id']:p.get('footprint') for p in parts}
def pads():
    for r,(x,y,a) in PL.items():
        c,s=math.cos(math.radians(a)),math.sin(math.radians(a))
        if isinstance(fpt[r],dict) and 'pads' in fpt[r]: L=[(str(q[0]),q[1],q[2],q[3],q[4],0,len(q)>5,'ELLIPSE' if len(q)>5 else 'RECT') for q in fpt[r]['pads']]
        else: L=[(str(q['num']),*q['at'],q['width'],q['height'],q.get('angle') or 0,q['layer']==12 or r in TH,q['shape']) for q in geo[r]['pads']]
        for n,u,v,w,h,ang,th,shape in L:
            net=pins[r].get(n,'NC'); X,Y=x+u*c-v*s,y+u*s+v*c; t=math.radians(a+ang); m,k=max(w,h),min(w,h); e=(math.cos(t),math.sin(t)) if w>=h else (-math.sin(t),math.cos(t))
            yield r,n,net,X,Y,m,k,e,th,shape
SENS={'ETH_P1':2.5,'ETH_P2':2.5,'ETH_P3':2,'UIO4':2,'UIO5':2,'USB_DM':1.5,'USB_DP':1.5,'FPGA_RST_N':2,'HOST_SCK':1.5,'P_SCK':1.5}
PRIO=['ETH_P1','ETH_P2','ETH_P3','USB_DM','USB_DP','UIO4','UIO5','HOST_SCK','P_SCK','UI4','UIO0','UIO1','HOST_MOSI','P_MOSI','HOST_MISO','HOST_CS_N','P_CS_N','UO1','UO2','UO3']
import shapely
from shapely.geometry import LineString,Point,Polygon,box
from shapely.ops import unary_union
from shapely.strtree import STRtree
def opened(g):
    out=[]
    for p in polys(g):
        for r,n,t in((5.3,2,0),(5.4,3,.02),(5.2,4,.05),(5.35,1,.1),(5.1,2,.3)):
            try: q=(p.simplify(t) if t else p).buffer(0); out.append(q.buffer(-r,n).buffer(r,n)); break
            except shapely.errors.GEOSException: pass
        else: raise SystemExit('ground estimate failed')
    return unary_union(out)
def polys(g): return [p for p in getattr(g,'geoms',[g]) if p.area>0]
width=lambda n:20 if n=='3V3' else 10
def solve(BOT,VIA,SLOT,ties):
    P=list(pads()); names=['GND']+sorted({p[2] for p in P}-{'GND','NC'}); nid={n:i+1 for i,n in enumerate(names)}; out=[]; free=len(names)+1
    for r,n,net,X,Y,m,k,e,th,shape in P:
        if net=='NC': i=free; free+=1
        else: i=nid[net]
        h=(m-k)/2; L=[(X-e[0]*h,Y-e[1]*h,X+e[0]*h,Y+e[1]*h,k/2)]
        if shape=='RECT': f=(-e[1],e[0]); L+=[(X+f[0]*o-e[0]*(m/2-1),Y+f[1]*o-e[1]*(m/2-1),X+f[0]*o+e[0]*(m/2-1),Y+f[1]*o+e[1]*(m/2-1),1) for o in(k/2-1,1-k/2)]+[(X+e[0]*o-f[0]*(k/2-1),Y+e[1]*o-f[1]*(k/2-1),X+e[0]*o+f[0]*(k/2-1),Y+e[1]*o+f[1]*(k/2-1),1) for o in(m/2-1,1-m/2)]     # all four edges
        out+=[f'{a:.2f} {b:.2f} {c:.2f} {d:.2f} {q:.2f} {2 if th else 0} {i} {int(th)}' for a,b,c,d,q in L]
    for r,L in NPTH.items():
        x,y,a=PL[r]; c,s=math.cos(math.radians(a)),math.sin(math.radians(a))
        for u,v,q in L: out.append(f'{x+u*c-v*s:.2f} {y+u*s+v*c:.2f} {x+u*c-v*s:.2f} {y+u*s+v*c:.2f} {q+4} 2 {free} 1'); free+=1
    T=collections.defaultdict(list)
    for p in P:
        if p[2] not in('NC','GND'): T[p[2]].append(p)
    order=PRIO+sorted(set(T)-set(PRIO)-{'3V3'},key=lambda n:max(q[3] for q in T[n])-min(q[3] for q in T[n])+max(q[4] for q in T[n])-min(q[4] for q in T[n]))+['3V3']
    N=[]
    for i,(r,n,net,X,Y,*_,th,shape) in enumerate(q for q in P if q[2]=='GND' and not q[8]): N.append(f'GND#{r}.{n} 1 0 1 0 0 1\n{X:.3f} {Y:.3f} 0')
    for n in order:
        if len(T[n])<2: continue
        N.append(f"{n} {nid[n]} {1 if n=='3V3' else 0} 0 0 {SENS.get(n,1 if n in PRIO else .5)} {len(T[n])}\n"+'\n'.join(f'{q[3]:.3f} {q[4]:.3f} {2 if q[8] else 0}' for q in T[n]))
    g=[q for q in P if q[2]=='GND' and q[8] and q[0] in('J1','J2','J3')]   # GNDTREE: tie the header grounds with tracks, so signals cannot cut them off
    N.append(f'GND#TREE 1 0 0 0 0 {len(g)}\n'+'\n'.join(f'{q[3]:.3f} {q[4]:.3f} 2' for q in g))
    for k,(p,q) in enumerate(ties): N.append(f'GND#TIE{k} 1 0 0 0 0 2\n{p[3]:.3f} {p[4]:.3f} {2 if p[8] else 0}\n{q[3]:.3f} {q[4]:.3f} 2')
    inp=f'{W} {BOT} {VIA} 60\n{len(OUTLINE)}\n'+'\n'.join(f'{a} {b}' for a,b in OUTLINE)+f'\n{len(out)}\n'+'\n'.join(out)+f'\n{len(N)}\n'+'\n'.join(N)+'\n'
    r=subprocess.run(['./router','200',str(SLOT),*sys.argv[6:8]],input=inp,capture_output=True,text=True); log=r.stderr.strip().split('\n')
    seg=[];via=[];cur=None; term={n:[(q[3],q[4]) for q in T[n]] for n in T}
    for l in r.stdout.split('\n'):
        q=l.split()
        if not q: continue
        if q[0]=='N': cur=q[1]; net='GND' if cur.startswith('GND#') else cur
        elif q[0]=='S': seg.append([net,int(q[5])+1,*map(float,q[1:5])])
        elif q[0]=='V': via.append((net,float(q[1]),float(q[2])))
        elif q[0]=='V0': via.append(('GND',float(q[1]),float(q[2])))
    via=list(dict.fromkeys(via))      # ground nets may share a via
    # join the grid to the exact pad centres
    ends=collections.defaultdict(set); [ends[s[0]].update({(s[2],s[3],s[1]),(s[4],s[5],s[1])}) for s in seg]
    for p in P:
        if p[2]=='NC': continue
        g=(round(p[3]/5)*5.0,round(p[4]/5)*5.0)
        for l in(1,2):
            if (*g,l) in ends[p[2]] and g!=(p[3],p[4]): seg.append([p[2],l,*g,p[3],p[4]])
    return P,seg,via,log
def plane(P,seg,via):
    """estimate of the ground fill: pieces per layer, which hang together, loose pads, uncovered length"""
    pc=[]
    for l in(1,2):
        o=[LineString([(a,b),(c,d)]).buffer(width(n)/2+8,4) for n,q,a,b,c,d in seg if q==l and n!='GND']+[Point(x,y).buffer(13.8+8,4) for n,x,y in via if n!='GND']
        for r,n,net,X,Y,m,k,e,th,sh in P:
            if net!='GND' and(th or l==1): h=(m-k)/2; o.append(LineString([(X-e[0]*h,Y-e[1]*h),(X+e[0]*h,Y+e[1]*h)]).buffer(k/2+8,cap_style=1 if sh!='RECT' else 3))
        g=opened(shapely.set_precision(Polygon(OUTLINE).buffer(-16,join_style=2).difference(unary_union(o)),.01))
        g=unary_union([g]+[LineString([(a,b),(c,d)]).buffer(5) for n,q,a,b,c,d in seg if q==l and n=='GND']); pc+=[(l,p) for p in polys(g)]
    T={l:(STRtree([p for q,p in pc if q==l]),[i for i,(q,_) in enumerate(pc) if q==l]) for l in(1,2)}; par=list(range(len(pc)))
    def f(a):
        while par[a]!=a: a=par[a]
        return a
    at=lambda l,X,Y,r:[T[l][1][j] for j in T[l][0].query(Point(X,Y).buffer(r),predicate='intersects')]
    J=[(x,y,14) for n,x,y in via if n=='GND']+[(p[3],p[4],p[6]/2+9) for p in P if p[2]=='GND' and p[8]]
    for x,y,r in J:
        I=at(1,x,y,r)+at(2,x,y,r)
        for k in I[1:]: par[f(I[0])]=f(k)
    ar=collections.Counter()
    for i,(l,p) in enumerate(pc): ar[f(i)]+=p.area
    main=ar.most_common(1)[0][0]; ok=lambda l,x,y,r:any(f(i)==main for i in at(l,x,y,r))
    loose=[p for p in P if p[2]=='GND' and not(ok(1,p[3],p[4],p[6]/2+9) or(p[8] and ok(2,p[3],p[4],p[6]/2+9)))]
    bad={(x,y) for n,x,y in via if n=='GND' and not(ok(1,x,y,14) or ok(2,x,y,14))}
    U=collections.Counter()
    for l in(1,2):
        m=[p for i,(q,p) in enumerate(pc) if q==3-l and f(i)==main]; t=[]
        for p in m:
            for i in range(int(p.bounds[0]//200),int(p.bounds[2]//200)+1):
                for j in range(int(p.bounds[1]//200),int(p.bounds[3]//200)+1):
                    c=shapely.clip_by_rect(p,i*200,j*200,i*200+200,j*200+200)
                    if not c.is_empty: t.append(c)
        R=STRtree(t)
        for n,q,a,b,c,d in seg:
            if q==l and n!='GND': g=LineString([(a,b),(c,d)]); U[n]+=max(0,g.length-sum(g.intersection(t[k]).length for k in R.query(g,predicate='intersects')))*.0254
    return loose,bad,U,ok
if __name__=='__main__':
    # myroute.py <project or -> <bottom cost> <via cost> <slot cost> <json>
    import os
    B_,V_,S_=(float(x) for x in sys.argv[2:5]); ties=[]; REUSE=os.environ.get('REUSE')
    if REUSE: d=json.load(open('routing.json')); seg,via=d['seg'],d['via']; print('reusing routing.json')
    # pads that the fill reached only through slivers in earlier tries: always tied to ground by a track
    HARD=['D4.2','D5.2','D6.2','D7.2','D8.2','TP3.1','A1.28','U1.2','U1.8','U2.2','U2.8','U13.2','C14.2','C9.2','R70.2','Q1.2','U10.7','C15.2']
    if not REUSE:
        g=[p for p in pads() if p[2]=='GND']
        ties=[(p,min((q for q in g if q[8] and q[0]!=p[0] and q[0]+'.'+q[1] not in HARD),key=lambda q:math.hypot(p[3]-q[3],p[4]-q[4]))) for p in g if p[0]+'.'+p[1] in HARD]
    for it in range(0 if REUSE else 4):
        P,seg,via,log=solve(B_,V_,S_,ties); loose,bad,U,ok=plane(P,seg,via)
        L=collections.Counter();Bt=collections.Counter();Vn=collections.Counter(v[0] for v in via)
        for n,l,a,b,c,d in seg: L[n]+=math.hypot(a-c,b-d)*.0254; Bt[n]+=math.hypot(a-c,b-d)*.0254*(l==2)
        S=[n for n in L if n!='GND']; tl=sum(L[n] for n in S); print(log[-2],f"| {tl/1000:.2f} m, bottom {100*sum(Bt[n] for n in S)/tl:.0f} %, {sum(Vn[n] for n in S)} signal vias, no ground {100*sum(U[n] for n in S)/tl:.1f} %, fast nets {100*sum(U[n] for n in PRIO)/sum(L[n] for n in PRIO):.1f} %, loose {[p[0]+'.'+p[1] for p in loose]}, stray vias {len(bad)}",flush=True)
        score=(int(re.search(r'conflicts (\d+)',log[-2])[1])+int(re.search(r'failed (\d+)',log[-2])[1]),len(loose),sum(U[n] for n in S))
        if it==0 or score<best: best=score; keep=(seg,via,loose,bad,U,L,Vn,S)
        if not loose and not score[0]: break
        mains=[p for p in P if p[2]=='GND' and p[8] and p not in loose]
        have={(p[0],p[1]) for p,_ in ties}; ties+=[(p,min(mains,key=lambda q:math.hypot(p[3]-q[3],p[4]-q[4]))) for p in loose if(p[0],p[1]) not in have]
    if not REUSE:
        seg,via,loose,bad,U,L,Vn,S=keep; print('KEPT conflicts %d, loose ground pads %s, no ground %.1f %%'%(best[0],[p[0]+'.'+p[1] for p in loose],100*best[2]/sum(L[n] for n in S)))
        used={(s[2],s[3]) for s in seg if s[0]=='GND'}|{(s[4],s[5]) for s in seg if s[0]=='GND'}
        via=[v for v in via if not(v[0]=='GND' and(v[1],v[2]) in bad and(v[1],v[2]) not in used)]
        print(' '.join(f'{n}:{L[n]:.0f}mm/{Vn[n]}v/{100*U[n]/max(L[n],.1):.0f}%' for n in PRIO)); json.dump(dict(seg=seg,via=via),open(sys.argv[5] if len(sys.argv)>5 else 'routing.json','w'))
    if sys.argv[1]!='-':
        o=sys.argv[1]; shutil.rmtree(o,ignore_errors=True); shutil.copytree('board',o); f=f'{o}/pcb/PCB1.epcb2'; t=open(f).read().rstrip('\n'); tk=max(int(x) for x in re.findall(r'"ticket":(\d+)',t)); J=lambda h,b:json.dumps(h,separators=(',',':'))+'||'+json.dumps(b,separators=(',',':'))+'|'
        L=[]
        for n,l,a,b,c,d in seg: tk+=1; L.append(J(dict(type='LINE',ticket=tk,id=secrets.token_hex(8)),dict(partitionId='',groupId=0,netName=n,layerId=l,startX=a,startY=b,endX=c,endY=d,width=width(n),locked=False,zIndex=-1)))
        for n,x,y in via: tk+=1; L.append(J(dict(type='VIA',ticket=tk,id=secrets.token_hex(8)),dict(partitionId='',groupId=0,netName=n,ruleName='',centerX=x,centerY=y,holeDiameter=11.811,viaDiameter=27.559,viaType='NORMAL',topSolderExpansion=None,bottomSolderExpansion=None,locked=False,unusedInnerLayers=[],propagationDelay=0)))
        open(f,'w').write(t+'\n'+'\n'.join(L)+'\n')
