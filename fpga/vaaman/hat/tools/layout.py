# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
import json,math
from placement import PL,SIZE,MM
from circuit import parts,sheet,SER,SR,sig
geo={p['ref']:p for p in json.load(open('geometry.json'))['parts']}
P={p['id']:p for p in parts}; place={}; wires=[]; flags=[]; ports=[]; dirs={}; ported=set()
used={}
for p in parts:
    for v in p['pins'].values(): used.setdefault(v,set()).add(sheet[p['id']])
cross={n for n,s in used.items() if len(s)>1}-{'3V3','GND','NC'}
def put(r,x,y,a=0): place[r]=[x,y,a]
def tip(r,n,d=False):
    x,y,a=place[r]; c,s=round(math.cos(math.radians(a))),round(math.sin(math.radians(a)))
    q=next(q for q in geo[r]['pins'] if q['num']==str(n)); u,v=q['at']; rot=q['rotation']
    if rot in(0,180): e=(1 if u>0 else -1,0)
    else: e=(0,1 if v>0 else -1)
    t=(x+u*c-v*s,y+u*s+v*c)
    return (*t,e[0]*c-e[1]*s,e[0]*s+e[1]*c) if d else t
def net(r,n): return P[r]['pins'][str(n)]
def W(n,s,*pts,label=True): wires.append(dict(net=n,sheet=s,points=[list(p) for p in pts],label=label))
def flag(n,s,x,y): flags.append(dict(net=n,sheet=s,at=[x,y],kind='up' if n=='3V3' else 'down'))
def port(n,s,x,y,dx,dy=0): ports.append(dict(net=n,sheet=s,at=[x,y],kind='BI')); dirs[f'{n}@{x},{y}']=dict(x=dx,y=dy); ported.add((n,s))
SHORT=set()
def stub(r,n,l=50,pl=50):                 # named stub; the first use of a cross-sheet net on a sheet gets the port
    x,y,dx,dy=tip(r,n,True); N=net(r,n); s=sheet[r]
    if N in cross and (N,s) not in ported:
        if (r,dx,dy,x-10*dy,y+10*dx) in SHORT or (r,dx,dy,x+10*dy,y-10*dx) in SHORT: pl+=45     # neighbours take turns, so ports do not touch
        else: SHORT.add((r,dx,dy,x,y))
        W(N,s,(x,y),(x+dx*pl,y+dy*pl),label=False); port(N,s,x+dx*pl,y+dy*pl,dx,dy)
    else: W(N,s,(x,y),(x+dx*l,y+dy*l))
def run(r,n,*mid,to,label=True): assert net(r,n)==net(*to),(r,n,to); W(net(r,n),sheet[r],tip(r,n),*mid,tip(*to),label=label)
def vert(r,x,y):                          # two-pin part standing, pin 1 on top
    put(r,x,y,270)
    for n,yy,d in((1,y+20,1),(2,y-20,-1)):
        N=net(r,n)
        if N in('3V3','GND'): W(N,sheet[r],(x,yy),(x,yy+10*d),label=False); flag(N,sheet[r],x,yy+10*d)
        elif N in cross and (N,sheet[r]) not in ported: W(N,sheet[r],(x,yy),(x,yy+50*d),label=False); port(N,sheet[r],x,yy+50*d,0,d)
        else: W(N,sheet[r],(x,yy),(x,yy+60*d))
def chain(r1,r2,x,y,l=45):                # stub - r1 - r2 - stub
    put(r1,x,y); put(r2,x+80,y); stub(r1,1,l); run(r1,2,to=(r2,1),label=False); stub(r2,2,l)
def side(r,left=50,right=50):               # stubs on every connected pin
    for k,n in P[r]['pins'].items():
        if n!='NC': stub(r,k,left if tip(r,k,True)[2]<0 else right)
# ===== 1 header
put('J1',265,570); side('J1',60,60)
for i,n in enumerate(SER): r=SR[n]; put(r,605+195*(i//7),720-55*(i%7)); stub(r,1,45); stub(r,2,50,35)
for k in range(5): vert(f'R{58+k}',480+75*k,220)
put('R45',270,250); stub('R45',1,65); stub('R45',2,65)
put('SW1',200,130); stub('SW1',1,75); stub('SW1',4,50)
vert('C8',880,240); vert('C12',930,240)
for k in(1,2,3): put(f'TP{k}',945+55*k,240); stub(f'TP{k}',1,25)
for k in range(1,5):
    geo[f'H{k}']=dict(pins=[dict(num='1',at=[-20,0],rotation=0)]); put(f'H{k}',810+75*k,120)
# ===== 2 host
put('A1',310,590); side('A1',70,70)
for i,r in enumerate(['R42','R43','R44','R67','R68','R69','R66']): put(r,880,735-55*i); stub(r,1,60); stub(r,2,60)
for k in range(8): vert(f'R{50+k}',80+85*k,190)
put('R63',880,215,270); put('R64',880,125,270); W('3V3',2,(880,235),(880,245),label=False); flag('3V3',2,880,245); run('R63',2,to=('R64',1)); W('GND',2,(880,105),(880,95),label=False); flag('GND',2,880,95); vert('C13',1000,150)
# ===== 3 switches, analyzer
for u,x,y in(('U10',290,620),('U11',850,620),('U12',290,260)): put(u,x,y); side(u,60,60)
for c,x,y in(('C15',510,490),('C16',1070,490),('C17',510,130)): vert(c,x,y)
put('J3',770,240); [stub('J3',k,60) for k in range(1,11)]
put('U13',1000,280); side('U13',60,60); vert('C14',1000,140)
# ===== 4 CAN, RS-485
for u,rt,c,ox in(('U1','R1','C1',0),('U2','R3','C2',560)):
    put(u,250+ox,660); side(u,60,60); put(rt,430+ox,600); stub(rt,1,45); stub(rt,2,45); vert(c,430+ox,700)
put('U3',290,350); side('U3',60,60); vert('C3',500,350); vert('R5',90,190); vert('R7',200,190); vert('R8',310,190); put('R6',440,190); stub('R6',1,50); stub('R6',2,50)
put('U9',790,300); side('U9',60,60); vert('C18',1010,300)
# ===== 5 Ethernet, I2C, USB, flash
put('J7',440,690); [stub('J7',k,60) for k in(1,2,3,6)]
put('C5',160,710); stub('C5',1,50); stub('C5',2,50); put('R11',160,660); stub('R11',1,50); stub('R11',2,50)
put('U4',290,560); side('U4',60,60); vert('C4',90,500)
put('D2',490,555); put('D3',490,465); [stub(d,k,40) for d in('D2','D3') for k in(1,2,3)]
put('U5',830,660); side('U5',60,60); vert('R12',700,550); vert('R13',790,550); vert('C6',1010,560)
put('J8',340,320); [stub('J8',k) for k in(2,3,4)]; W('GND',5,(330,370),(330,380),(380,380)); W('GND',5,(330,280),(330,270),label=False); flag('GND',5,330,270)
put('D1',330,160); [stub('D1',k,40) for k in range(1,7)]
vert('R16',100,310); vert('R17',210,310)
put('U6',870,300); side('U6',55,55); vert('R18',760,150); vert('C7',930,150)
# ===== 6 expansion, infrared, 1-Wire, LED
put('J2',290,560); [stub('J2',k+1,60) for k in range(32)]
for k,(x,y) in enumerate(((670,690),(860,690),(1050,690),(670,490),(860,490))): put(f'D{4+k}',x,y); [stub(f'D{4+k}',n,30) for n in range(1,7)]
put('R46',185,250); put('Q1',305,250); stub('R46',1,45); W('IR_B',6,tip('R46',2),(245,250)); W('IR_B',6,(245,250),tip('Q1',1),label=False)
put('R70',245,210,270); W('IR_B',6,(245,250),(245,230),label=False); W('GND',6,(245,190),(245,180),label=False); flag('GND',6,245,180)
W('GND',6,(305,230),(305,220),label=False); flag('GND',6,305,220); W('IR_K',6,(305,270),(305,285),(360,285))
put('R47',130,110); put('D9',230,110); stub('R47',1,45); run('R47',2,to=('D9',1),label=False); stub('D9',2)
put('U7',505,205); [stub('U7',k,45) for k in(1,2,3)]; vert('C9',400,120)
put('U8',750,230); [stub('U8',k,45) for k in(1,2,3)]; vert('R48',620,165); vert('C10',780,130)
put('D10',1020,230); [stub('D10',k,40) for k in(1,2,3,4)]; put('R65',930,90); stub('R65',1,45); stub('R65',2,45); vert('C11',1100,150)
B=[("FPGA HEADER","Vaaman OUTER 2x20. 5 V pins 1 and 3 are left open.",1,[30,330,520,795],"J1"),
("SERIES RESISTORS","One per signal, next to the header. F_ = header side.",1,[530,330,1150,795]," ".join(SR.values())),
("RESET","1k lets the button win over the Pico.",1,[30,60,430,320],"R45 SW1"),
("INPUT PULL-UPS","An input that no circuit drives rests high.",1,[440,60,840,320],"R58 R59 R60 R61 R62"),
("SUPPLY, SCOPE GROUNDS, SCREW HOLES","",1,[850,60,1150,320],"C8 C12 TP1 TP2 TP3 H1 H2 H3 H4"),
("HOST BRIDGE AND CIRCUIT SELECT: PICO 2","Powered by its own USB; only GND is shared. No select on GP26-28: not safe while unpowered.",2,[30,330,610,795],"A1"),
("HOST LINK, SERIAL TEST","GP3-5 and GP12 stay inputs until used.",2,[620,330,1150,795],"R42 R43 R44 R66 R67 R68 R69"),
("SELECT PULL-UPS","Low = circuit on. Pico off or in reset: every circuit off.",2,[30,60,750,320],"R50 R51 R52 R53 R54 R55 R56 R57"),
("VAAMAN 3.3 V SENSE","Half of 3V3. Missing: the Pico releases its pins.",2,[760,60,1150,320],"R63 R64 C13"),
("SWITCH: LOOPBACK, INFRARED","",3,[30,410,580,795],"U10 C15"),("SWITCH: I2C, CAN RECEIVE","One of I2C, USB, CAN at a time.",3,[590,410,1150,795],"U11 C16"),
("SWITCH: USB, FLASH","USB pull-up on = plugged in.",3,[30,60,580,400],"U12 C17"),
("LOGIC ANALYZER","Channels as in capture/wiring.json.",3,[590,60,810,400],"J3"),
("ANALYZER D6","UIO1, or CANL while CAN is on.",3,[820,60,1150,400],"U13 C14"),
("CAN A","",4,[30,500,580,795],"U1 R1 C1"),("CAN B","Same pair as CAN A.",4,[590,500,1150,795],"U2 R3 C2"),
("RS-485 TRANSCEIVER","UIO3 high = send. 4.7k wins over the FPGA's weak pull-up.",4,[30,60,600,490],"U3 C3 R5 R6 R7 R8"),
("RS-485 SECOND NODE (RECEIVER)","",4,[610,60,1150,490],"U9 C18"),
("ETHERNET 10BASE-T","",5,[30,415,590,795],"J7 R11 C5 D2 D3 U4 C4"),
("I2C","24C02 at address 0x57; the Pico plays 0x50.",5,[600,430,1150,795],"U5 R12 R13 C6"),
("USB LOW SPEED DEVICE","Cable 5 V not connected.",5,[30,60,590,405],"J8 R16 R17 D1"),
("SPI FLASH","",5,[600,60,1150,420],"U6 R18 C7"),
("EXPANSION","3.3 V ONLY",6,[30,330,560,795],"J2"),("ESD PROTECTION OF THE EXPANSION HEADER","",6,[570,330,1150,795],"D4 D5 D6 D7 D8"),
("INFRARED 38 kHz","",6,[30,60,560,320],"R46 R70 Q1 R47 D9 U7 C9"),("1-WIRE THERMOMETER","",6,[570,60,850,320],"U8 R48 C10"),("RGB LED (WS2812B-V6)","Its data output goes back to the Pico.",6,[860,60,1150,320],"D10 R65 C11")]
d={"name":"tessera-hat","sheets":6,"sheetNames":["1 Header","2 Host and select","3 Switches and analyzer","4 CAN and RS-485","5 Ethernet I2C USB Flash","6 Expansion IR 1-Wire LED"],"powers":{"3V3":"up","GND":"down"},
"blocks":[dict(title=t,desc=e,sheet=s,parts=r.split()) for t,e,s,_,r in B],"parts":parts,
"sch":dict(place=place,wires=wires,flags=flags,ports=ports,frames={str(i+1):b[3] for i,b in enumerate(B)}),"board":{"width":round(SIZE*MM,1),"height":round(SIZE*MM,1),"layers":2},"pcb":{"mode":"placed-only","place":{r:list(v) for r,v in PL.items()},"rules":{"clearance":7,"trackWidth":8}}}
inb=[q for b in B for q in b[4].split()]; assert sorted(inb)==sorted(P),set(P)^set(inb)
for _,_,s,_,r in B:
    for q in r.split(): assert sheet[q]==s,q
json.dump(d,open('design.json','w'),indent=1); json.dump(dirs,open('portdirs.json','w'),indent=1)
print(len(place),'placed of',len(parts),'| wires',len(wires),'ports',len(ports),'flags',len(flags))
