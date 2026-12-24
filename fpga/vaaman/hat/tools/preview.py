# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Quick picture of placement, labels and (if given) a routing json."""
import json,sys
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
import myroute; from placement import *
k=.0254; f,ax=plt.subplots(figsize=(17,17)); ax.fill(*zip(*OUT_MM),fc='#1c6b3c',ec='k')
if len(sys.argv)>2:
    d=json.load(open(sys.argv[2]))
    for n,l,a,b,c,e in d['seg']: ax.plot([a*k,c*k],[b*k,e*k],color='#7fe0a0' if l==1 else '#4f7fff',lw=1.3,zorder=2 if l==1 else 1,alpha=.55)
for r,b in boxes(geometry()).items(): ax.add_patch(plt.Rectangle(b[:2],b[2]-b[0],b[3]-b[1],fill=False,ec='#cfe',lw=.8,ls=':' if r=='A1' else '-'))
for q in myroute.pads(): ax.add_patch(plt.Circle((q[3]*k,q[4]*k),q[6]*k/2,color='#e8b84a',zorder=3))
s=json.load(open('silk.json'))
for t in s['texts']+s['refs']: ax.text(t['x']*k,t['y']*k,t['text'],rotation=t['rot'],ha='center',va='center',color='w',fontsize=t['size']*k*9.3*1.02,family='monospace',zorder=4)
ax.set_aspect('equal'); ax.set_xlim(-2,88); ax.set_ylim(-2,87); ax.axis('off'); f.tight_layout(pad=0); f.savefig(sys.argv[1],dpi=88)
