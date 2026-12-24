# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Checks EasyEDA's exported netlist against the wire lists in tessera/fpga/vaaman/parts/*.py and pins.csv.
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
# Everything below is typed from the tests' own wire lists and the datasheets. Closed = channels of the 74CBTLV3125 (low enable) that a test switches on.
OE={1:(2,3),4:(5,6),10:(9,8),13:(12,11)}                       # 74CBTLV3125 data sheet: enable pin: (A, B)
SELPIN=dict(LOOP='1',I2C='2',USB='19',CAN='20',FLASH='24',IR='25',RS485='27',ETH='29')      # Pico pins of GP0 GP1 GP14 GP15 GP18 GP19 GP21 GP22
SERIES=[f'R{k}' for k in range(21,46)]+['R66','R67','R68','R69']
def groups(on):
    par={}
    def f(a):
        while par.get(a,a)!=a: a=par[a]
        return a
    def join(a,b): par[f(a)]=f(b)
    for r in SERIES: join(pin[r,'1'],pin[r,'2'])
    lo={pin['A1',SELPIN[s]] for s in on}
    for u in('U10','U11','U12'):
        for oe,(a,b) in OE.items():
            if pin[u,str(oe)] in lo: join(pin[u,str(a)],pin[u,str(b)])
    s=pin['U13','6'] in lo; join(pin['U13','4'],pin['U13','3' if s else '1'])      # SN74LVC1G3157: S low = B1 (pin 3), high = B2 (pin 1)
    return f
val={p['id']:p.get('value') for p in parts}
def J(n): return ('J1',str(n))
G=J(19);V=J(2);A=lambda k:('A1',str(k))
def drivers(f,on):      # push-pull outputs of the chips that are on, per net: two on one net is a conflict
    D=[('U1','4'),('U2','4'),('U7','1')]+([('U3','1'),('U9','1')] if 'RS485' in on else [])+([('U4','1')] if 'ETH' in on else [])+([('U6','2')] if 'FLASH' in on else [])
    D+=[J(n) for n in(30,5,6,24,13,15,16,18)]            # uo[0:7]
    c={}
    for d in D: c.setdefault(f(pin[d]),[]).append(d)
    return {k:v for k,v in c.items() if len(v)>1}
def test(name,on,links,apart=()):
    f=groups(on); g=lambda x:f(pin[x])
    miss=[(a,b) for a,b in links if g(a)!=g(b)]; short=[(a,b) for a,b in apart if g(a)==g(b)]; dd=drivers(f,on)
    ok(not miss and not short and not dd and f('3V3')!=f('GND'),f'{name} [{" ".join(on) or "all off"}]: missing {miss} joined {short} two drivers {dd}'); return f
ok(all(pin[J(n)]=='GND' for n in(19,20,21,22,26,27,28,37,38)) and all(pin[J(n)]=='3V3' for n in(2,4,39,40)) and not pin.get(J(1)) and not pin.get(J(3)),'header power pins; 5 V open')
ok(not any(pin.get(A(k)) for k in(30,35,36,37,39,40)),'Pico supply pins are not tied to the Vaaman')
ok(len({pin['A1',p] for p in SELPIN.values()})==8 and all(sum(pin[f'R{r}',a]==pin['A1',p] and pin[f'R{r}',b]=='3V3' and val[f'R{r}']=='10k' for r in range(50,58) for a,b in('12','21'))==1 for p in SELPIN.values()),'eight selects, each with one 10k to 3.3 V: off by default')
ok(set(SELPIN.values())<={str(k) for k in(1,2,4,5,6,7,9,10,11,12,14,15,16,17,19,20,21,22,24,25,26,27,29)},'every select is on GP0-GP22, safe with the Pico unpowered')
ok(all((pin[u,'7'],pin[u,'14'])==('GND','3V3') for u in('U10','U11','U12')) and (pin['U13','2'],pin['U13','5'])==('GND','3V3'),'switch supplies')
link=[(A(14),J(10)),(A(15),J(7)),(A(4),J(8)),(A(9),J(30)),(A(26),J(23)),(A(3),G)]
f=test('host link',[],link)
sig=[f(pin[J(n)]) for n in range(4,41) if pin.get(J(n)) not in('3V3','GND')]
ok(len(set(sig))==len(sig)==25,f'all off: the {len(sig)} FPGA signals are separate')
par=[('U1','4'),('U2','4'),('U7','1'),('U6','1'),('J8','2'),('J8','3'),('U5','5'),('U5','6'),A(21),A(22)]
ok(not {f(pin[q]) for q in par}&set(sig),'all off: CAN receive, IR receiver, flash select, USB, 24C02 and Pico I2C are cut from the FPGA')
test('smoke.py --jumper',['LOOP'],[(J(5),J(29)),(J(6),J(9))],[(J(5),J(6))])
test('uart (Pico plays the CP2102)',[],[(A(16),J(29)),(A(17),J(18))])
test('i2c.py',['I2C'],[(A(21),J(31)),(A(22),J(35)),(('U5','5'),J(31)),(('U5','6'),J(35))],[(('J8','2'),J(31)),(('U2','4'),J(35))])
ok([pin['U5',k] for k in'1234']==['3V3','3V3','3V3','GND'] and pin['U5','7']=='GND' and pin['U5','8']=='3V3','24C02: address 0x57, writable')
ok({pin['R12','1'],pin['R12','2']}=={'3V3',pin['A1','21']} and {pin['R13','1'],pin['R13','2']}=={'3V3',pin['A1','22']} and val['R12']==val['R13']=='4.7k','4.7k pull-ups on the I2C side of the switch')
test('can.py',['CAN'],[(('U1','1'),J(34)),(('U1','4'),J(36)),(('U2','1'),J(33)),(('U2','4'),J(35)),(('U1','7'),('U2','7')),(('U1','6'),('U2','6')),(('J3','7'),('U1','6')),*[((u,k),G) for u in('U1','U2') for k in'28'],*[((u,'3'),V) for u in('U1','U2')]],[(('U1','6'),('U1','7')),(('U5','6'),J(35)),(('J8','3'),J(35))])
test('rs-485',['RS485'],[(('U3','4'),J(5)),(('U3','3'),J(25)),(('U3','1'),J(11)),(('U9','1'),J(9)),(('U3','2'),('U9','2')),(('U3','6'),('U9','6')),(('U3','7'),('U9','7')),(('U9','3'),G),(('U3','8'),V),(('U9','8'),V)],[(('U3','6'),('U3','7')),(('U3','6'),('J7','1'))])
ok({pin['R5','1'],pin['R5','2']}=={pin['U3','3'],'GND'} and val['R5']=='4.7k','RS-485 direction rests low')
test('eth_send.py and eth_recv.py',['ETH'],[(('J7','1'),('U4','6')),(('J7','2'),('U4','7')),(('U4','1'),J(9)),(('U4','3'),G),(('U4','8'),V),(('J7','6'),J(36))],[(('U1','4'),J(36)),(('J7','1'),('J7','2'))])
ok({pin['C5','1'],pin['C5','2']}=={pin['R37','2'] if pin['R37','1'].startswith('F_') else pin['R37','1'],pin['J7','3']} or {groups([])(pin['C5',k]) for k in'12'}=={groups([])(pin[J(32)]),pin['J7','3']},'TD+ goes through 100 nF to jack P3')
ok({pin['R11','1'],pin['R11','2']}=={pin['J7','1'],pin['J7','2']} and val['R11']=='100R','100 ohm across the receive pair')
test('usb_mouse.py',['USB'],[(('J8','2'),J(31)),(('J8','3'),J(35)),(('J8','4'),G),(('U12','9'),J(31))],[(('U5','5'),J(31)),(('U2','4'),J(35))])
ok({pin['R16','1'],pin['R16','2']}=={'3V3',pin['U12','9']} and val['R16']=='1.5k' and {pin['R17','1'],pin['R17','2']}=={'GND',pin['J8','3']} and val['R17']=='1k' and not pin.get(('J8','1')),'USB: switched 1.5k on D-, 1k on D+, cable 5 V open')
test('spi flash',['FLASH'],[(('U6','1'),J(13)),(('U6','6'),J(24)),(('U6','5'),J(6)),(('U6','2'),J(12)),(('U6','4'),G),*[(('U6',k),V) for k in'378']])
ok({pin['R18','1'],pin['R18','2']}=={'3V3',pin['U6','1']},'flash select rests high')
test('infrared',['IR'],[(('R46','1'),J(5)) if groups(['IR'])(pin['R46','1'])==groups(['IR'])(pin[J(5)]) else (('R46','2'),J(5)),(('Q1','2'),G),(('Q1','3'),('D9','2')),(('U7','1'),J(14)),(('U7','2'),G),(('U7','3'),V)])
ok({pin['R46','1'],pin['R46','2']}=={pin['U10','8'],pin['Q1','1']} and {pin['R70','1'],pin['R70','2']}=={pin['Q1','1'],'GND'} and {pin['R47','1'],pin['R47','2']}=={'3V3',pin['D9','1']},'infrared LED driver')
test('1-wire',[],[(('U8','2'),J(17)),(('U8','1'),G),(('U8','3'),V)]); ok({pin['R48','1'],pin['R48','2']}=={'3V3',pin['U8','2']},'1-Wire pull-up')
test('rgb led',[],[(('D10','4'),J(16)),(('D10','1'),V),(('D10','3'),G)]); ok({pin['R65','1'],pin['R65','2']}=={pin['D10','2'],pin['A1','31']},'RGB LED data output to GP26')
test('4-lane link',[],link+[(A(5),J(11)),(A(6),J(12)),(A(7),J(14)),(A(10),J(15)),(A(11),J(16)),(A(12),J(18))])
ok({pin['R63','1'],pin['R63','2']}=={'3V3',pin['A1','34']} and {pin['R64','1'],pin['R64','2']}=={'GND',pin['A1','34']} and val['R63']==val['R64'],'GP28 sees half of 3.3 V')
for n,r in((29,58),(9,59),(11,60),(12,61),(14,62)): ok({groups([])(pin[f'R{r}',k]) for k in'12'}=={'3V3',groups([])(pin[J(n)])} and val[f'R{r}']=='100k',f'100k pull-up on header pin {n}')
def through(n):
    a=pin[J(n)]; r=[k for k in SERIES if a in(pin[k,'1'],pin[k,'2'])]; return val[r[0]] if len(r)==1 else r
ok([through(n) for n in(32,36,31,35)]==['47R','47R','33R','33R'],'10BASE-T pins see 47 ohm, USB pins 33 ohm')
ok(all(isinstance(through(n),str) for n in(5,6,7,8,9,10,11,12,13,14,15,16,17,18,24,25,29,30,31,32,33,34,35,36)),'every FPGA signal except reset has exactly one series resistor')
ok(pin['SW1','1']==pin[J(23)] and pin['SW1','4']=='GND' and val['R45']=='1k','reset button on pin 23; 1k between it and GP20')
f=groups([]);ok(all(any({pin[f'R{r}',a] for a in'12'}=={pin[u,'6'],pin[u,'7']} and val[f'R{r}']=='120R' for r in rs) for u,rs in(('U1',(1,3)),('U2',(1,3)),('U3',(6,)))),'terminations: 120 ohm twice on CAN, once on RS-485')
test('esd',[],[(('D1','1'),('J8','2')),(('D1','3'),('J8','3')),(('D1','2'),G),(('D1','5'),V),(('D2','1'),('J7','1')),(('D2','2'),('J7','2')),(('D3','1'),('J7','3')),(('D3','2'),('J7','6')),(('D2','3'),G),(('D3','3'),G)])
w=json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)),'../../capture/wiring.json')))['channels']
H={'uo[1]':5,'uo[2]':6,'uo[3]':24,'uo[4]':13,'uo[5]':15,'uo[6]':16,'uio[0]':31,'uio[1]':35}
test('capture/wiring.json',[],[(('J3',str(int(c[1])+1)),J(H[s])) for s,c in w.items()])
prot={pin[f'D{d}',k] for d in range(4,9) for k in'1346'}; ex={pin['J2',str(k)] for k in range(1,33)}; proto=[5,6,24,13,15,16,18,29,9,11,12,14,31,35,33,25,32,36,17,34]
ok({f(pin[J(n)]) for n in proto}<={f(x) for x in ex} and prot==ex-{'3V3','GND'},'expansion header carries all 20 protocol pins, each with ESD protection')
need={'U1':'3','U2':'3','U3':'8','U4':'8','U9':'8','U5':'8','U6':'8','U10':'14','U11':'14','U12':'14','U13':'5'}
ok(all(pin[u,k]=='3V3' for u,k in need.items()),'supply pins of the chips')
print('FAILED' if bad else 'ALL PASS',bad)
