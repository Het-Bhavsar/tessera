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
def stub(r,n,l=50,pl=10):                 # named stub; the first use of a cross-sheet net on a sheet gets the port
    x,y,dx,dy=tip(r,n,True); N=net(r,n); s=sheet[r]
    if N in cross and (N,s) not in ported: W(N,s,(x,y),(x+dx*pl,y+dy*pl),label=False); port(N,s,x+dx*pl,y+dy*pl,dx,dy)
    else: W(N,s,(x,y),(x+dx*l,y+dy*l))
def run(r,n,*mid,to,label=True): assert net(r,n)==net(*to),(r,n,to); W(net(r,n),sheet[r],tip(r,n),*mid,tip(*to),label=label)
def vert(r,x,y):                          # two-pin part standing, pin 1 on top
    put(r,x,y,270)
    for n,yy,d in((1,y+20,1),(2,y-20,-1)):
        N=net(r,n)
        if N in('3V3','GND'): W(N,sheet[r],(x,yy),(x,yy+10*d),label=False); flag(N,sheet[r],x,yy+10*d)
        else: W(N,sheet[r],(x,yy),(x,yy+40*d))
def chain(r1,r2,x,y,l=45):                # stub - r1 - r2 - stub
    put(r1,x,y); put(r2,x+80,y); stub(r1,1,l); run(r1,2,to=(r2,1),label=False); stub(r2,2,l)
# ===== 1 header
put('J1',250,570)
for k,n in P['J1']['pins'].items():
    if n!='NC': stub('J1',k,60,30)
for i,n in enumerate(SER): r=SR[n]; put(r,560+220*(i//7),720-55*(i%7)); stub(r,1,45); stub(r,2)
put('JP1',170,240); put('R45',250,240); stub('JP1',1,65); run('JP1',2,to=('R45',1),label=False); stub('R45',2)
put('SW1',200,130); stub('SW1',1,75); stub('SW1',4,50)
vert('C8',520,180); vert('C12',600,180)
for k in(1,2,3): put(f'TP{k}',680+120*k,180); stub(f'TP{k}',1,45)
for k in range(1,5):
    geo[f'H{k}']=dict(pins=[dict(num='1',at=[-20,0],rotation=0)]); put(f'H{k}',620+110*k,110)
# ===== 2 host
put('A1',310,590)
for k,n in P['A1']['pins'].items():
    if n!='NC': stub('A1',k,60)
for i,r in enumerate(['R42','R43','R44','JP33','JP34','JP35','JP36','JP37','JP38']): put(r,880,735-45*i); stub(r,1); stub(r,2,60)
put('J3',190,170); [stub('J3',k,45) for k in range(1,11)]
put('JP4',370,230); put('JP5',370,130); [stub(j,k,45) for j in('JP4','JP5') for k in(1,2,3)]
put('JP6',620,230); put('JP7',620,170); put('J4',770,170); stub('JP6',1); stub('JP7',1); run('JP6',2,(690,230),(690,200),to=('J4',1)); run('JP7',2,to=('J4',2)); stub('J4',3,45)
flag('GND',2,705,140); put('JP2',990,210); put('JP3',990,140); [stub(j,k,60) for j in('JP2','JP3') for k in(1,2)]
# ===== 3 CAN, RS-485
put('J5',960,470); stub('J5',1,60); stub('J5',2,60,60); stub('J5',3,60)
for u,a,b,rs,rt,jt,c,ox in(('U1','JP8','JP9','R2','R1','JP30','C1',0),('U2','JP10','JP11','R4','R3','JP31','C2',560)):
    put(u,330+ox,660); put(a,190+ox,700); put(b,190+ox,610); stub(a,1); stub(b,1)
    run(a,2,(270+ox,700),(270+ox,675),to=(u,1)); run(b,2,(270+ox,610),(270+ox,645),to=(u,4)); stub(u,2,40); stub(u,3,40); stub(u,7,60); stub(u,6,60)
    put(rs,420+ox,720); run(u,8,(385+ox,675),(385+ox,720),to=(rs,1),label=False); W('GND',3,(440+ox,720),(455+ox,720),(455+ox,710),label=False); flag('GND',3,455+ox,710)
    chain(rt,jt,340+ox,575); vert(c,520+ox,650)
put('U3',330,320); put('JP12',190,390); put('JP14',190,320,180); put('JP13',190,250); stub('JP12',1); stub('JP13',1); stub('JP14',3); stub('JP14',1,45)
run('JP12',2,(270,390),(270,335),to=('U3',1)); run('JP13',2,(270,250),(270,305),to=('U3',4))
W('RS_DE',3,(210,320),(250,320)); W('RS_DE',3,(250,320),(250,325),(290,325),label=False); W('RS_DE',3,(250,320),(250,315),(290,315),label=False)
for k in(5,6,7,8): stub('U3',k,60)
chain('R6','JP32',420,430); put('J6',590,320); [stub('J6',k,60) for k in(1,2,3)]
vert('R5',150,150); vert('R7',280,150); vert('R8',380,150); vert('C3',480,150)
put('U4',890,250); put('JP15',775,310); stub('JP15',1); run('JP15',2,(830,310),(830,265),to=('U4',1))
for y in(255,245,235): W('GND',3,(850,y),(820,y),label=False)
for a,b in((255,245),(245,235),(235,210)): W('GND',3,(820,a),(820,b),label=False)
flag('GND',3,820,210)
put('JP17',1000,310); put('JP16',1000,190); stub('U4',8,25); stub('U4',5,25)
run('U4',7,(965,255),(965,310),to=('JP17',2),label=False); run('U4',6,(965,245),(965,190),to=('JP16',2),label=False)
for j in('JP17','JP16'): stub(j,1,60); stub(j,3,60)
vert('C4',720,130)
# ===== 4 Ethernet, I2C, USB, flash
put('J7',500,630); put('JP19',170,730); put('JP18',170,670); put('C5',290,670); stub('JP18',1); stub('JP19',1)
run('JP19',2,(375,730),(375,700),to=('J7',6)); run('JP18',2,to=('C5',1)); run('C5',2,(350,670),(350,680),to=('J7',3))
put('R11',320,580,90)
W('ETH_P2',4,(390,660),(365,660),(365,620),(320,620)); W('ETH_P2',4,(320,620),(320,600),label=False); W('ETH_P2',4,(320,620),(290,620),label=False); port('ETH_P2',4,290,620,-1)
W('ETH_P1',4,(390,640),(375,640),(375,540),(320,540)); W('ETH_P1',4,(320,540),(320,560),label=False); W('ETH_P1',4,(320,540),(290,540),label=False); port('ETH_P1',4,290,540,-1)
for d,y in(('D2',605),('D3',515)): put(d,110,y); [stub(d,k,40) for k in(1,2,3)]
put('U5',1010,600)
for y in(620,610,600,590): W('GND',4,(970,y),(950,y),label=False)
for a,b in((620,610),(610,600),(600,590),(590,570)): W('GND',4,(950,a),(950,b),label=False)
flag('GND',4,950,570); [stub('U5',k,50) for k in(5,6,7,8)]
for j,k,y in(('JP20','JP22',710),('JP21','JP23',660)): put(j,765,y); put(k,890,y); stub(j,1); run(j,2,to=(k,1)); stub(k,2,60)
for r,x in(('R12',710),('R13',800)):
    put(r,x,565,270); W('3V3',4,(x,585),(x,595),label=False); flag('3V3',4,x,595); W(net(r,2),4,(x,545),(x,535),label=False); port(net(r,2),4,x,535,0,-1)
vert('C6',890,550)
put('JP24',160,330); put('JP25',160,270); stub('JP24',1); stub('JP25',1); stub('JP24',2,60); stub('JP25',2,60)
vert('R16',110,150); vert('R17',190,150); put('D1',330,170); [stub('D1',k,40) for k in range(1,7)]
put('J8',450,320); [stub('J8',k) for k in(2,3,4)]; W('GND',4,(440,370),(440,380),(490,380)); W('GND',4,(440,280),(440,270),label=False); flag('GND',4,440,270)
put('U6',950,260); [stub('U6',k,45) for k in range(1,9)]
for j,y in(('JP26',340),('JP27',285),('JP28',230),('JP29',175)): put(j,690,y); stub(j,1); stub(j,2,55)
vert('R18',820,140); vert('C7',920,140)
# ===== 5 expansion, infrared, 1-Wire, LED
for k,(x,y) in enumerate(((590,680),(830,680),(1050,680),(590,520),(830,520))): put(f'D{4+k}',x,y); [stub(f'D{4+k}',n,40) for n in range(1,7)]
put('J2',215,560); [stub('J2',k+1,60) for k in range(32)]
put('JP39',150,230); put('R46',240,230); put('Q1',330,230); stub('JP39',1); run('JP39',2,to=('R46',1),label=False); run('R46',2,to=('Q1',1),label=False)
W('GND',5,(330,210),(330,200),label=False); flag('GND',5,330,200); W('IR_K',5,(330,250),(330,265),(385,265))
put('R47',150,110); put('D9',240,110); stub('R47',1,45); run('R47',2,to=('D9',1),label=False); stub('D9',2)
put('JP40',480,215); stub('JP40',1); stub('JP40',2); put('U7',500,130); [stub('U7',k,45) for k in(1,2,3)]; vert('C9',370,120)
put('JP41',700,250); stub('JP41',1); stub('JP41',2); put('U8',740,160); [stub('U8',k,45) for k in(1,2,3)]; vert('R48',620,160); vert('C10',800,160)
put('JP42',980,250); stub('JP42',1); stub('JP42',2); put('D10',1040,160); [stub('D10',k,40) for k in(1,3,4)]; vert('C11',890,150)
B=[("FPGA HEADER","Vaaman OUTER 2x20. 5 V pins 1 and 3 are left open.",1,[30,330,470,795],"J1"),
("SERIES RESISTORS","One per signal, next to the header. F_ = header side.",1,[480,330,1150,795]," ".join(SR.values())),
("RESET","R45 lets the button win over the Pico. JP1 off with bridge firmware from before 21 Dec 2026.",1,[30,60,430,320],"JP1 R45 SW1"),
("SUPPLY, SCOPE GROUNDS, SUPPORT HOLES","",1,[440,60,1150,320],"C8 C12 TP1 TP2 TP3 H1 H2 H3 H4"),
("HOST BRIDGE: PICO 2","Powered by its own USB; only GND is shared.",2,[30,330,610,795],"A1"),
("HOST LINK","JP33-JP38: 4-lane link; take JP12, JP29, JP40, JP6 off.",2,[620,330,1150,795],"R42 R43 R44 JP33 JP34 JP35 JP36 JP37 JP38"),
("LOGIC ANALYZER","Upper position = capture/wiring.json. Lower: UART test (D4), CAN test (D6).",2,[30,60,510,320],"J3 JP4 JP5"),
("USB-SERIAL: CP2102","Its 3V3 and 5V pins stay open.",2,[520,60,820,320],"J4 JP6 JP7"),
("LOOPBACK","Only with JP7 and JP15 off.",2,[830,60,1150,320],"JP2 JP3"),
("CAN A","JP9 off for Ethernet.",3,[30,540,580,795],"U1 JP8 JP9 R1 R2 JP30 C1"),("CAN B","JP11 off for I2C and USB.",3,[590,540,1150,795],"U2 JP10 JP11 R3 R4 JP31 C2"),
("CAN SCREW TERMINAL","",3,[650,410,1150,530],"J5"),
("RS-485 TRANSCEIVER","JP14 upper: UIO3 decides. Lower: always send.",3,[30,60,640,530],"U3 JP12 JP13 JP14 R5 R6 R7 R8 JP32 J6 C3"),
("LINE RECEIVER: RS-485 OR ETHERNET","JP16 and JP17: both upper = RS-485, both lower = Ethernet.",3,[650,60,1150,400],"U4 JP15 JP16 JP17 C4"),
("ETHERNET 10BASE-T","",4,[30,470,640,795],"J7 JP18 JP19 R11 C5 D2 D3"),
("I2C","JP22, JP23 off when the Pico plays the memory.",4,[650,470,1150,795],"U5 JP20 JP21 JP22 JP23 R12 R13 C6"),
("USB LOW SPEED DEVICE","JP20, JP21, JP11 off. Cable 5 V not connected.",4,[30,60,560,410],"J8 JP24 JP25 R16 R17 D1"),
("SPI FLASH","",4,[570,60,1150,410],"U6 JP26 JP27 JP28 JP29 R18 C7"),
("EXPANSION","3.3 V ONLY",5,[30,330,430,795],"J2"),("ESD PROTECTION OF THE EXPANSION HEADER","",5,[440,330,1150,795],"D4 D5 D6 D7 D8"),
("INFRARED 38 kHz","",5,[30,60,560,320],"JP39 R46 Q1 R47 D9 JP40 U7 C9"),("1-WIRE THERMOMETER","",5,[570,60,850,320],"JP41 U8 R48 C10"),("RGB LED (WS2812B-V6)","",5,[860,60,1150,320],"JP42 D10 C11")]
d={"name":"tessera-hat","sheets":5,"sheetNames":["1 Header","2 Host","3 CAN and RS-485","4 Ethernet I2C USB Flash","5 Expansion IR 1-Wire LED"],"powers":{"3V3":"up","GND":"down"},
"blocks":[dict(title=t,desc=e,sheet=s,parts=r.split()) for t,e,s,_,r in B],"parts":parts,
"sch":dict(place=place,wires=wires,flags=flags,ports=ports,frames={str(i+1):b[3] for i,b in enumerate(B)}),"board":{"width":round(SIZE*MM,1),"height":round(SIZE*MM,1),"layers":2},"pcb":{"mode":"placed-only","place":{r:list(v) for r,v in PL.items()},"rules":{"clearance":7,"trackWidth":8}}}
inb=[q for b in B for q in b[4].split()]; assert sorted(inb)==sorted(P),set(P)^set(inb)
for _,_,s,_,r in B:
    for q in r.split(): assert sheet[q]==s,q
json.dump(d,open('design.json','w'),indent=1); json.dump(dirs,open('portdirs.json','w'),indent=1)
print(len(place),'placed of',len(parts),'| wires',len(wires),'ports',len(ports),'flags',len(flags))
