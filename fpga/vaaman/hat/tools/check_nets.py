# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Checks EasyEDA's exported netlist against the wire lists in fpga/vaaman/parts/*.py and pins.csv.
Header pin numbers and chip pins are typed here from those files and datasheets, not taken from circuit.py."""
import json,csv,os,re
from circuit import parts
N=json.load(open('netlist.json')); pin={(p['ref'],k):v for p in N['parts'] for k,v in p['pins'].items()}
bad=0
def ok(c,t):
    global bad; bad+=not c; print('PASS' if c else 'FAIL',t)
want={(p['id'],k):v for p in parts for k,v in p['pins'].items() if v!='NC'}
got={k:v for k,v in pin.items() if v}
ok(want==got,f'client netlist equals the design: {len(want)} connected pins {[(k,want.get(k),got.get(k)) for k in set(want)|set(got) if want.get(k)!=got.get(k)][:5]}')
def groups(jumpers):                         # nets joined by the fitted jumpers, e.g. 'JP4:1-2'
    par={}
    def f(a):
        while par.get(a,a)!=a:a=par[a]
        return a
    for j in list(jumpers)+SERIES:
        r,_,s=j.partition(':'); a,b=(s or '1-2').split('-'); par[f(pin[r,a])]=f(pin[r,b])
    return f
SERIES=[f'R{k}' for k in range(21,46)]   # series resistors: conduct, values checked below
def J(n): return ('J1',str(n))
def test(name,jumpers,links,apart=()):
    f=groups(jumpers); g=lambda x:f(pin[x])
    miss=[(a,b) for a,b in links if g(a)!=g(b)]; short=[(a,b) for a,b in apart if g(a)==g(b)]
    rails=f('3V3')!=f('GND')
    sig=[f(pin[J(n)]) for n in range(1,41) if pin.get(J(n)) and pin[J(n)] not in('3V3','GND')]
    ok(not miss and not short and rails, f'{name}: missing {miss} shorted {short}'); return f,sig
G=J(19);V=J(2)
ok(all(pin[J(n)]=='GND' for n in(19,20,21,22,26,27,28,37,38)) and all(pin[J(n)]=='3V3' for n in(2,4,39,40)) and not pin.get(J(1)) and not pin.get(J(3)),'header power pins; 5 V open')
test('host link',['JP1'],[(('A1','14'),J(10)),(('A1','15'),J(7)),(('A1','4'),J(8)),(('A1','9'),J(30)),(('A1','26'),J(23)),(('A1','3'),G)])
ok(not any(pin.get(('A1',str(k))) for k in(36,37,39,40)),'Pico supply pins are not tied to the Vaaman')
test('can.py',['JP8','JP9','JP10','JP11','JP5:2-3','JP30','JP31'],[(('U1','1'),J(34)),(('U1','4'),J(36)),(('U2','1'),J(33)),(('U2','4'),J(35)),(('U1','7'),('U2','7')),(('U1','6'),('U2','6')),(('J3','7'),('U1','6')),*[((u,'2'),G) for u in('U1','U2')],*[((u,'3'),V) for u in('U1','U2')]],[(('U1','6'),('U1','7'))])
eth=['JP15','JP16:2-3','JP17:2-3','JP18','JP19']
test('eth_recv.py',eth,[(('J7','1'),('U4','6')),(('J7','2'),('U4','7')),(('U4','1'),J(9)),(('U4','2'),G),(('U4','3'),G),(('U4','8'),V),(('C5','1'),J(32)),(('C5','2'),('J7','3')),(('J7','6'),J(36)),(('R11','1'),('J7','1')),(('R11','2'),('J7','2'))],[(('U4','6'),('U3','6')),(('U4','7'),('U3','7'))])
test('rs-485 loop',['JP13','JP14:1-2','JP15','JP16:1-2','JP17:1-2'],[(('U3','4'),J(5)),(('U3','3'),V),(('U3','2'),V),(('U3','6'),('U4','6')),(('U3','7'),('U4','7')),(('U4','1'),J(9))],[(('U4','6'),('J7','1')),(('U3','6'),('U3','7'))])
test('i2c.py / hunt --pico',['JP20','JP21'],[(('A1','21'),J(31)),(('A1','22'),J(35)),(('R12','2'),J(31)),(('R13','2'),J(35)),(('R12','1'),V),(('R13','1'),V)],[(('U5','5'),J(31)),(('U5','6'),J(35))])
test('hunt --eeprom',['JP20','JP21','JP22','JP23'],[(('U5','5'),J(31)),(('U5','6'),J(35)),(('U5','8'),V),*[(('U5',k),G) for k in'12347']])
test('usb_mouse.py',['JP24','JP25'],[(('J8','2'),J(31)),(('R16','2'),('J8','2')),(('R16','1'),V),(('J8','3'),J(35)),(('R17','1'),('J8','3')),(('R17','2'),G),(('J8','4'),G)],[(('R12','2'),J(31)),(('R13','2'),J(35))])
ok(not pin.get(('J8','1')),'USB 5 V is not connected')
test('uart.py',['JP6','JP7','JP4:2-3'],[(('J4','1'),J(18)),(('J4','2'),J(29)),(('J4','3'),J(27)),(('J3','5'),J(16))])
test('smoke.py --jumper',['JP2','JP3'],[(J(5),J(29)),(J(6),J(9))])
test('spi flash',['JP26','JP27','JP28','JP29'],[(('U6','1'),J(13)),(('U6','6'),J(24)),(('U6','5'),J(6)),(('U6','2'),J(12)),(('U6','4'),G),*[(('U6',k),V) for k in'378']])
val={p['id']:p.get('value') for p in parts}
def through(n): # value of the series resistor between header pin n and the rest of the board
    a=pin[J(n)]; r=[k for k in SERIES if a in(pin[k,'1'],pin[k,'2'])]; return val[r[0]] if len(r)==1 else r
ok([through(n) for n in(32,36,31,35)]==['47R','47R','33R','33R'],'10BASE-T pins see 47 ohm, USB pins 33 ohm')
ok(all(isinstance(through(n),str) for n in(5,6,7,8,9,10,11,12,13,14,15,16,17,18,24,25,29,30,31,32,33,34,35,36)),'every FPGA signal except reset has exactly one series resistor')
f=groups([]);ok(pin['SW1','1']==pin[J(23)] and pin['SW1','4']=='GND' and val['R45']=='1k' and pin['A1','26'] in(pin['R45','1'],pin['R45','2']),'reset button on pin 23; 1k between it and Pico GP20')
test('4-lane link',[f'JP{k}' for k in range(33,39)],[(('A1','5'),J(11)),(('A1','6'),J(12)),(('A1','7'),J(14)),(('A1','10'),J(15)),(('A1','11'),J(16)),(('A1','12'),J(18))])
test('infrared',['JP39','JP40'],[(('R46','1'),J(5)),(('R46','2'),('Q1','1')),(('Q1','2'),G),(('Q1','3'),('D9','2')),(('D9','1'),('R47','2')),(('R47','1'),V),(('U7','1'),J(14)),(('U7','2'),G),(('U7','3'),V)])
test('1-wire',['JP41'],[(('U8','2'),J(17)),(('U8','1'),G),(('U8','3'),V),(('R48','2'),J(17)),(('R48','1'),V)])
test('rgb led',['JP42'],[(('D10','4'),J(16)),(('D10','1'),V),(('D10','3'),G)])
test('esd',[],[(('D1','1'),('J8','2')),(('D1','3'),('J8','3')),(('D1','2'),G),(('D1','5'),V),(('D2','1'),('J7','1')),(('D2','2'),('J7','2')),(('D3','1'),('J7','3')),(('D3','2'),('J7','6')),(('D2','3'),G),(('D3','3'),G)])
prot={pin[f'D{d}',k] for d in range(4,9) for k in'1346'}
test('terminations',['JP30','JP31','JP32'],[(('R1','2'),('U1','6')),(('R1','1'),('U1','7')),(('R3','2'),('U2','6')),(('R6','1'),('U3','6')),(('R6','2'),('U3','7')),(('J5','1'),('U1','7')),(('J5','2'),('U1','6')),(('J5','3'),G),(('J6','1'),('U3','6')),(('J6','2'),('U3','7')),(('J6','3'),G)])
w=json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'../../capture/wiring.json')))['channels']
H={'uo[1]':5,'uo[2]':6,'uo[3]':24,'uo[4]':13,'uo[5]':15,'uo[6]':16,'uio[0]':31,'uio[1]':35}
test('capture/wiring.json',['JP4:1-2','JP5:1-2'],[(('J3',str(int(c[1])+1)),J(H[s])) for s,c in w.items()])
f=groups([]); sig=[f(pin[J(n)]) for n in range(4,41) if pin.get(J(n)) not in('3V3','GND')]
ok(len(set(sig))==len(sig)==25-0,f'no jumper fitted: all {len(sig)} FPGA signals separate')
ex={pin['J2',str(k)] for k in range(1,33)}; proto=[5,6,24,13,15,16,18,29,9,11,12,14,31,35,33,25,32,36,17,34]
ex2={f(x) for x in ex}
ok(all(f(pin[J(n)]) in ex2 for n in proto) and prot==ex-{'3V3','GND'},'expansion header carries all 20 protocol pins, each with ESD protection')
print('FAILED' if bad else 'ALL PASS',bad)
