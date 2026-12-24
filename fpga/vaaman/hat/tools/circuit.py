# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Tessera HAT: parts and nets only (no coordinates). Pins: tessera-hat/fpga/vaaman/pins.csv + parts/*.py."""
R0805=lambda k:{"name":k+"0805_HAND","designator":k,"pads":[[1,-41,0,45,55],[2,41,0,45,55]],"outline":[-70,-35,70,35]}
hdr=lambda n:{"auto":"HDR%d"%n,"hole":40}
FPGA={1:"NC",3:"NC",2:"3V3",4:"3V3",39:"3V3",40:"3V3",5:"UO1",6:"UO2",24:"UO3",13:"UO4",15:"UO5",16:"UO6",18:"UO7",
 29:"UI3",9:"UI4",11:"UI5",12:"UI6",14:"UI7",31:"UIO0",35:"UIO1",33:"UIO2",25:"UIO3",32:"UIO4",36:"UIO5",17:"UIO6",34:"UIO7",
 10:"HOST_SCK",7:"HOST_CS_N",8:"HOST_MOSI",30:"HOST_MISO",23:"FPGA_RST_N",**{p:"GND" for p in (19,20,21,22,26,27,28,37,38)}}
assert sorted(FPGA)==list(range(1,41))
parts=[]; sheet={}
def add(s,**p): parts.append(p); sheet[p['id']]=s
def two_col(names):               # odd left, even right, pin 1 on top; list is bottom->top
    ks=sorted(names,reverse=True); return [f"{k}:{names[k]}:P:{'L' if k%2 else 'R'}" for k in ks]
def res(s,i,v,a,b): add(s,id=i,symbol="RES",footprint=R0805("R"),name=v,value=v,pins={"1":a,"2":b})
def cap(s,i,v,a="3V3",b="GND"): add(s,id=i,symbol="CAP",footprint=R0805("C"),name=v,value=v,pins={"1":a,"2":b})
def jp(s,i,label,a,b): add(s,id=i,symbol={"name":"JUMPER2","designator":"JP","pins":["1:1:P:L","2:2:P:R"]},footprint=hdr(2),name=label,value=label,pins={"1":a,"2":b})
def jp3(s,i,label,a,mid,b): add(s,id=i,symbol={"name":"JUMPER3","designator":"JP","pins":["2:2:P:L","3:3:P:R","1:1:P:R"]},footprint=hdr(3),name=label,value=label,pins={"1":a,"2":mid,"3":b})
def zig(name,n):   # 2-row header seen from the top: pin 1 bottom left, 2 above it, odd row below, even row above
    return {"name":name,"designator":"J","pads":[[k,-50*(n//2-1)+100*((k-1)//2),(-50 if k%2 else 50),60,60,40] for k in range(1,n+1)],"outline":[-50*(n//2)-5,-105,50*(n//2)+5,105]}
def con(s,i,label,nets):
    n=len(nets); add(s,id=i,symbol={"name":"CONN_"+i,"designator":"J","pins":[f"{k}:{nets[k-1]}:P:L" for k in range(n,0,-1)]},footprint=hdr(n),name=label,value=label,pins={str(k+1):v for k,v in enumerate(nets)})
def ic(s,i,name,lcsc,pins): add(s,id=i,ic=name,lcsc=lcsc,pins={str(k):v for k,v in pins.items()})

# ---- sheet 1: FPGA header with one series resistor per protocol signal (header side = F_<net>)
SER={**{f"UO{i}":"47R" for i in range(1,8)},**{f"UI{i}":"100R" for i in range(3,8)},"UIO0":"33R","UIO1":"33R","UIO2":"100R","UIO3":"100R","UIO4":"47R","UIO5":"47R","UIO6":"100R","UIO7":"100R","HOST_MISO":"33R"}
FH={k:("F_"+n if n in SER else n) for k,n in FPGA.items()}
nm={k:n for k,n in FPGA.items()}; nm[1]=nm[3]="5V"
add(1,id="J1",symbol={"name":"VAAMAN_FPGA_2X20","designator":"J","pins":two_col(nm)},footprint=zig("SOCKET_2X20_ZIGZAG",40),name="VAAMAN FPGA HEADER (outer)",value="2x20 socket",pinoutSource="Vicharak Vaaman 0.3 pinout guide rev 0.3, page 'FPGA GPIOs'",pins={str(k):v for k,v in FH.items()})
SR={}
for k,(n,v) in enumerate(SER.items()): SR[n]=f"R{21+k}"; res(1,SR[n],v,"F_"+n,n)
jp(1,"JP1","RESET FROM PICO","FPGA_RST_N","RST_J"); res(1,"R45","1k","RST_J","PICO_RST_N")
ic(1,"SW1","HX-6x6x7.3-CJ FT through hole","C49234151",{1:"FPGA_RST_N",4:"GND",2:"NC",3:"NC"})
cap(1,"C8","10uF"); cap(1,"C12","10uF")
for k in(1,2,3): add(1,id=f"TP{k}",symbol={"name":"SCOPE_GND","designator":"TP","pins":["1:GND:P:L"]},footprint={"name":"SCOPE_GND_PIN","designator":"TP","pads":[[1,0,0,70,70,40]],"outline":[-50,-50,50,50]},name="SCOPE GND",value="SCOPE GND",pins={"1":"GND"})
# ---- sheet 2: Pico, analyzer, CP2102, loopback
PICO={1:"GP0",2:"GP1",3:"GND",4:"GP2",5:"GP3",6:"GP4",7:"GP5",8:"GND",9:"GP6",10:"GP7",11:"GP8",12:"GP9",13:"GND",14:"GP10",15:"GP11",16:"GP12",17:"GP13",18:"GND",19:"GP14",20:"GP15",
21:"GP16",22:"GP17",23:"GND",24:"GP18",25:"GP19",26:"GP20",27:"GP21",28:"GND",29:"GP22",30:"RUN",31:"GP26",32:"GP27",33:"AGND",34:"GP28",35:"VREF",36:"3V3OUT",37:"3V3EN",38:"GND",39:"VSYS",40:"VBUS"}
PN={14:"P_SCK",15:"P_CS_N",4:"P_MOSI",9:"HOST_MISO",26:"PICO_RST_N",21:"I2C_SDA",22:"I2C_SCL",5:"Q_MOSI1",6:"Q_MOSI2",7:"Q_MOSI3",10:"Q_MISO1",11:"Q_MISO2",12:"Q_MISO3"}
pp=[f"{k}:{PICO[k]}:P:L" for k in range(20,0,-1)]+[f"{k}:{PICO[k]}:P:R" for k in range(21,41)]
pads=[[k,-350,950-100*(k-1),66,66,40] for k in range(1,21)]+[[k,350,-950+100*(k-21),66,66,40] for k in range(21,41)]
add(2,id="A1",symbol={"name":"PICO2_SOCKET","designator":"A","pins":pp},footprint={"name":"PICO2_SOCKETS_2X20","designator":"A","pads":pads,"outline":[-413,-1004,413,1004]},name="PICO 2 (on sockets)",value="Pico 2",pinoutSource="EasyEDA library C41407547 (Raspberry Pi Pico 2)",
 pins={str(k):("GND" if PICO[k] in("GND","AGND") else PN.get(k,"NC")) for k in PICO})
for r,n in(("R42","SCK"),("R43","CS_N"),("R44","MOSI")): res(2,r,"33R","HOST_"+n,"P_"+n)
for k in(1,2,3): jp(2,f"JP{32+k}",f"4-LANE MOSI{k}",f"UI{4+k}",f"Q_MOSI{k}"); jp(2,f"JP{35+k}",f"4-LANE MISO{k}",f"UO{4+k}",f"Q_MISO{k}")
con(2,"J3","ANALYZER D0-D7",["UO1","UO2","UO3","UO4","LA_D4","UIO0","LA_D6","UO6","GND","GND"])
jp3(2,"JP4","D4 = UO5 / UO6","UO5","LA_D4","UO6"); jp3(2,"JP5","D6 = UIO1 / CANL","UIO1","LA_D6","CANL")
con(2,"J4","CP2102: RXD TXD GND",["CP_RXD","CP_TXD","GND"]); jp(2,"JP6","CP2102 RXD","UO7","CP_RXD"); jp(2,"JP7","CP2102 TXD","UI3","CP_TXD")
jp(2,"JP2","LOOP UO1-UI3","UO1","UI3"); jp(2,"JP3","LOOP UO2-UI4","UO2","UI4")
# ---- sheet 3: CAN, RS-485
for u,a,b,rs,rt,jt,c,tx,rx,n in (("U1","JP8","JP9","R2","R1","JP30","C1","UIO7","UIO5","CANA"),("U2","JP10","JP11","R4","R3","JP31","C2","UIO2","UIO1","CANB")):
    ic(3,u,"SN65HVD230DR","C12084",{1:n+"_TXD",2:"GND",3:"3V3",4:n+"_RXD",5:"NC",6:"CANL",7:"CANH",8:n+"_RS"})
    jp(3,a,n+" TXD",tx,n+"_TXD"); jp(3,b,n+" RXD",rx,n+"_RXD"); res(3,rs,"0R",n+"_RS","GND"); cap(3,c,"100nF")
    res(3,rt,"120R","CANH",n+"_TERM"); jp(3,jt,"120R ON",n+"_TERM","CANL")
def screw(s,i,label,nets): ic(s,i,"KF128-5.08-3P-AA","C474953",{k+1:v for k,v in enumerate(nets)})
screw(3,"J5","CAN",["CANH","CANL","GND"])
ic(3,"U3","MAX3485ESA+T","C18148",{1:"RS_RO",2:"RS_DE",3:"RS_DE",4:"RS_DI",5:"GND",6:"RS485_A",7:"RS485_B",8:"3V3"})
jp(3,"JP12","RS-485 RO","UI5","RS_RO"); jp3(3,"JP14","DE = ALWAYS / UIO3","3V3","RS_DE","UIO3"); jp(3,"JP13","RS-485 DI","UO1","RS_DI")
res(3,"R5","10k","RS_DE","GND"); cap(3,"C3","100nF")
res(3,"R6","120R","RS485_A","RS_TERM"); jp(3,"JP32","120R ON","RS_TERM","RS485_B"); res(3,"R7","560R","3V3","RS485_A"); res(3,"R8","560R","RS485_B","GND")
screw(3,"J6","RS-485",["RS485_A","RS485_B","GND"])
ic(3,"U4","MAX3485ESA+T","C18148",{1:"RCV_RO",2:"GND",3:"GND",4:"GND",5:"GND",6:"RCV_A",7:"RCV_B",8:"3V3"})
jp(3,"JP15","RECEIVER RO","UI4","RCV_RO"); cap(3,"C4","100nF")
jp3(3,"JP16","A = RS-485 / ETH","RS485_A","RCV_A","ETH_P1"); jp3(3,"JP17","B = RS-485 / ETH","RS485_B","RCV_B","ETH_P2")
# ---- sheet 4: Ethernet, I2C, USB, flash (47R of UIO4/5 and 33R of UIO0/1 are the series resistors on sheet 1)
ic(4,"J7","HR911105A_C12074","C12074",{1:"ETH_P1",2:"ETH_P2",3:"ETH_P3",6:"ETH_P6",**{k:"NC" for k in(4,5,7,8,9,10,11,12,"SH1","SH2")}})
jp(4,"JP18","ETH TD+","UIO4","ETH_TC"); jp(4,"JP19","ETH TD-","UIO5","ETH_P6"); cap(4,"C5","100nF","ETH_TC","ETH_P3"); res(4,"R11","100R","ETH_P1","ETH_P2")
for r,a,b in(("D2","ETH_P1","ETH_P2"),("D3","ETH_P3","ETH_P6")): ic(4,r,"PESD5V0U2BT,215","C85399",{1:a,2:b,3:"GND"})
ic(4,"U5","AT24C02C-SSHM-B","C615453",{1:"GND",2:"GND",3:"GND",4:"GND",5:"EE_SDA",6:"EE_SCL",7:"GND",8:"3V3"})
jp(4,"JP20","I2C SDA","UIO0","I2C_SDA"); jp(4,"JP21","I2C SCL","UIO1","I2C_SCL"); jp(4,"JP22","24C02 SDA","I2C_SDA","EE_SDA"); jp(4,"JP23","24C02 SCL","I2C_SCL","EE_SCL")
res(4,"R12","4.7k","3V3","I2C_SDA"); res(4,"R13","4.7k","3V3","I2C_SCL"); cap(4,"C6","100nF")
ic(4,"J8","921-111A1010D10200","C46392",{1:"NC",2:"USB_DM",3:"USB_DP",4:"GND",5:"GND",6:"GND"})
jp(4,"JP24","USB D-","UIO0","USB_DM"); jp(4,"JP25","USB D+","UIO1","USB_DP"); res(4,"R16","1.5k","3V3","USB_DM"); res(4,"R17","1k","USB_DP","GND")
ic(4,"D1","USBLC6-2SC6","C323793",{1:"USB_DM",6:"USB_DM",3:"USB_DP",4:"USB_DP",2:"GND",5:"3V3"})
ic(4,"U6","W25Q32JVSSIQ","C179173",{1:"FL_CS",2:"FL_DO",3:"3V3",4:"GND",5:"FL_DI",6:"FL_CLK",7:"3V3",8:"3V3"})
jp(4,"JP26","FLASH CS","UO4","FL_CS"); jp(4,"JP27","FLASH CLK","UO3","FL_CLK"); jp(4,"JP28","FLASH DI","UO2","FL_DI"); jp(4,"JP29","FLASH DO","UI6","FL_DO")
res(4,"R18","10k","3V3","FL_CS"); cap(4,"C7","100nF")
# ---- sheet 5: expansion with ESD, infrared, 1-Wire, RGB LED
EXP=["UO1","UO2","3V3","GND","UI4","GND","UI5","UI6","UO4","UI7","UO5","UO6","UIO6","UO7","GND","GND","GND","GND","UO3","GND","UIO3","GND","3V3","GND","UI3","GND","UIO0","UIO4","UIO2","UIO7","UIO1","UIO5"]   # column for column above the FPGA header, 10 grounds
add(5,id="J2",symbol={"name":"EXPANSION_2X16","designator":"J","pins":two_col({i+1:n for i,n in enumerate(EXP)})},footprint=zig("HEADER_2X16_ZIGZAG",32),name="EXPANSION - 3.3 V ONLY",value="2x16 header",pins={str(i+1):n for i,n in enumerate(EXP)})
sig=["UO1","UO2","UI5","UI4","UO4","UI6","UI7","UO5","UO6","UIO6","UO3","UO7","UIO3","UI3","UIO4","UIO0","UIO2","UIO7","UIO5","UIO1"]
for k in range(5): a=sig[4*k:4*k+4]; ic(5,f"D{4+k}","SRV05-4","C127538",{1:a[0],3:a[1],4:a[2],6:a[3],2:"GND",5:"3V3"})
jp(5,"JP39","IR LED","UO1","IR_IN"); res(5,"R46","1k","IR_IN","IR_B"); ic(5,"Q1","MMBT3904","C461745",{1:"IR_B",2:"GND",3:"IR_K"})
res(5,"R47","47R","3V3","IR_A"); ic(5,"D9","IR333-A","C264290",{1:"IR_A",2:"IR_K"})
ic(5,"U7","TSOP38238","C141632",{1:"IR_OUT",2:"GND",3:"3V3"}); jp(5,"JP40","IR RECEIVER","UI7","IR_OUT"); cap(5,"C9","100nF")
add(5,id="U8",symbol={"name":"DS18B20","designator":"U","pins":["3:VDD:P:L","2:DQ:P:L","1:GND:P:L"]},footprint={"name":"TO92_WIDE","designator":"U","pads":[[1,-100,0,70,70,40],[2,0,0,70,70,40],[3,100,0,70,70,40]],"outline":[-145,-60,145,100]},name="DS18B20",value="DS18B20",pinoutSource="EasyEDA library C5451632: 1 GND, 2 DQ, 3 VDD",pins={"1":"GND","2":"OW_DQ","3":"3V3"}); jp(5,"JP41","1-WIRE","UIO6","OW_DQ"); res(5,"R48","4.7k","3V3","OW_DQ"); cap(5,"C10","100nF")
ic(5,"D10","WS2812B-V6","C52917433",{1:"3V3",2:"NC",3:"GND",4:"LED_DIN"}); jp(5,"JP42","RGB LED","UO6","LED_DIN"); cap(5,"C11","100nF")
for k in range(1,5): add(1,id=f"H{k}",symbol={"name":"SUPPORT_HOLE","designator":"H","pins":["1:NC:P:L"]},footprint={"name":"HOLE_M3","designator":"H","pads":[[1,0,0,236,236,126]],"outline":[-118,-118,118,118]},name="M3 SUPPORT",value="M3",pins={"1":"NC"})
