# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Replaces the rectangle that build.js draws by the real board outline. usage: outline.py <project>"""
import json,re,sys
from placement import OUTLINE
f=sys.argv[1]+'/pcb/PCB1.epcb2'; L=open(f).read().split('\n'); n=0
for i,l in enumerate(L):
    if l.startswith('{"type":"POLY"') and '"polyType":"BOARD_OUTLINE"' in l:
        h,b=l.rstrip('|').split('||'); b=json.loads(b); q=OUTLINE+[OUTLINE[0]]
        b['path']=[*q[0],'L',*[v for p in q[1:] for v in p]]; L[i]=h+'||'+json.dumps(b,separators=(',',':'))+'|'; n+=1
assert n==1,n; open(f,'w').write('\n'.join(L)); print('outline set,',len(OUTLINE),'corners')
