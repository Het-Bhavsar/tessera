# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""PCB placement in mil, HAT seen from the top. x = Vaaman x; y = Vaaman y - Y0. Socket J1 is soldered on the underside.
v2: connectors sit near the header pins they use; expansion header directly above J1, column for column."""
from circuit import SER,SR,FPGA
MM=1/0.0254; W=H=3900; Y0=79.2
PL={}
def p(**k): PL.update(k)
p(J1=(round((4.77+53.03)/2*MM,1),round((81.94-Y0)*MM,1),0))
for n,r in SR.items():
    k=next(k for k,v in FPGA.items() if v==n); PL[r]=(round(PL['J1'][0]-950+100*((k-1)//2),1),320 if k%2==0 else 490,90)
p(H1=(170,3730,0),H2=(170,1800,0),H3=(3730,3730,0),H4=(3740,165,0))
# expansion header and its ESD parts
p(J2=(PL['J1'][0],760,0),D4=(505,955,0),D5=(790,955,0),D6=(1060,955,0),D7=(1530,955,0),D8=(1810,955,0),C8=(2200,250,0),C12=(110,330,90))
# Ethernet at the lower right, next to UIO4/UIO5
p(J7=(3385,690,90),D2=(2960,480,0),R11=(2960,590,0),JP16=(2790,430,0),JP17=(2680,430,0),U4=(2440,430,270),C4=(2440,610,0),JP15=(2170,430,90))
p(D3=(2960,790,0),C5=(2730,730,0),JP18=(2500,730,90),JP19=(2500,860,90))
# USB
p(J8=(3385,1480,90),D1=(3120,1480,90),R16=(3120,1630,0),R17=(3120,1330,0),JP24=(2920,1540,90),JP25=(2920,1420,90))
# I2C, flash
p(JP20=(2040,1150,0),JP21=(2140,1150,0),JP22=(2240,1150,0),JP23=(2340,1150,0),R12=(2040,1340,90),R13=(2140,1340,90),U5=(2540,1200,0),C6=(2690,1200,90))
p(JP26=(1300,1160,0),JP27=(1400,1160,0),JP28=(1500,1160,0),JP29=(1600,1160,0),U6=(1450,1480,0),R18=(1240,1480,90),C7=(1660,1480,90))
# infrared, 1-Wire, LED, loopback, reset
p(D10=(230,980,0),C11=(470,1095,90),JP42=(600,1150,0),U7=(170,1240,0),C9=(360,1240,90),JP40=(470,1275,0),D9=(170,1500,0),R47=(370,1500,90),Q1=(490,1500,0),R46=(610,1500,90),JP39=(720,1510,0))
p(U8=(970,1300,0),C10=(970,1200,0),R48=(1152,1300,90),JP41=(740,1312,0),JP2=(740,1118,0),JP3=(850,1118,0),SW1=(1000,1530,0),TP1=(1190,1770,0),TP2=(2800,1000,0),TP3=(3000,2350,0))
# host
p(A1=(1800,2894,0),R42=(1290,2544,0),R43=(1290,2444,0),R44=(1290,3544,0),JP1=(2300,1790,0),R45=(2400,1790,90))
for i in range(6): PL[f'JP{33+i}']=(1420+100*i,1790,0)
# analyzer, CP2102
p(J3=(3000,1980,270),JP4=(2650,1790,90),JP5=(2650,1660,90),J4=(3800,2350,0),JP6=(3600,2430,90),JP7=(3600,2310,90))
# CAN on the left
p(J5=(230,2530,270),U1=(640,2810,90),R1=(560,3010,0),JP30=(740,3010,90),R2=(640,2645,0),C1=(850,2850,90),JP8=(1080,2890,90),JP9=(1800,1150,0))
p(U2=(640,2250,90),R3=(560,2450,0),JP31=(740,2450,90),R4=(640,2085,0),C2=(850,2290,90),JP10=(1080,2330,90),JP11=(1900,1150,0))
# RS-485 on the right
p(J6=(3670,3050,90),U3=(3240,3050,270),R6=(3110,3310,0),JP32=(3310,3310,90),R7=(3110,3400,0),R8=(3310,3400,0),C3=(3270,3210,0),JP12=(2850,3170,90),JP14=(2850,3050,90),JP13=(1100,1120,0),R5=(3040,2900,90))
if __name__=='__main__':
    import json
    fp={f['ref']:f for f in json.load(open('geometry.json'))['footprints']}
    fp['J1']=dict(bbox=dict(x1=-1005,y1=-105,x2=1005,y2=105)); fp['J2']=dict(bbox=dict(x1=-805,y1=-105,x2=805,y2=105)); fp.setdefault('C12',fp['C8'])
    for k in range(1,5): fp[f'H{k}']=dict(bbox=dict(x1=-118,y1=-118,x2=118,y2=118))
    print('missing',set(fp)-set(PL),'extra',set(PL)-set(fp))
    box={}
    for r,(x,y,a) in PL.items():
        b=fp[r]['bbox']; c,s={0:(1,0),90:(0,1),180:(-1,0),270:(0,-1)}[a]
        q=[(u*c-v*s,u*s+v*c) for u in(b['x1'],b['x2']) for v in(b['y1'],b['y2'])]
        box[r]=(x+min(t[0] for t in q),y+min(t[1] for t in q),x+max(t[0] for t in q),y+max(t[1] for t in q))
    R=sorted(box)
    for i,a in enumerate(R):
        A=box[a]
        if A[0]<0 or A[1]<0 or A[2]>W or A[3]>H: print('edge',a,[round(v) for v in A])
        for b in R[i+1:]:
            B=box[b]
            if A[0]<B[2] and B[0]<A[2] and A[1]<B[3] and B[1]<A[3]: print('overlap',a,b)
