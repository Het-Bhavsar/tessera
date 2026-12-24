# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Gives the board the page numbers ("Channel ID") that the schematic netlist uses. EasyEDA numbers the pages in the order it loads them; a different order alone makes its netlist check complain. usage: channel.py <project> <raw schematic netlist>"""
import json,re,sys
f=sys.argv[1]+'/pcb/PCB1.epcb2'; ch={c['props']['Unique ID']:c['props']['Channel ID'] for c in json.load(open(sys.argv[2]))['components'].values()}
t=open(f).read(); n=0
def r(m):
    global n; n+=1; return f'"Channel ID":"{ch[m[2]]}","Unique ID":"{m[2]}"'
t=re.sub(r'"Channel ID":"([^"]*)","Unique ID":"([^"]*)"',r,t); assert n==len(ch),(n,len(ch)); open(f,'w').write(t); print('channel ids set',n)
