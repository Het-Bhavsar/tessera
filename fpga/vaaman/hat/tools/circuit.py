# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
"""Tessera HAT v0.4 (no jumpers, the Pico 2 selects the circuits): parts and nets only (no coordinates). Pins: fpga/vaaman/pins.csv + parts/*.py."""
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
for k in range(3,8): res(1,f"R{55+k}","100k","3V3",f"UI{k}")             # R58-R62: an input that nobody drives rests high
res(1,"R45","1k","FPGA_RST_N","PICO_RST_N")
ic(1,"SW1","HX-6x6x7.3-CJ FT through hole","C49234151",{1:"FPGA_RST_N",4:"GND",2:"NC",3:"NC"})
cap(1,"C8","10uF"); cap(1,"C12","10uF")
for k in(1,2,3): add(1,id=f"TP{k}",symbol={"name":"SCOPE_GND","designator":"TP","pins":["1:GND:P:L"]},footprint={"name":"SCOPE_GND_PIN","designator":"TP","pads":[[1,0,0,70,70,40]],"outline":[-50,-50,50,50]},name="SCOPE GND",value="SCOPE GND",pins={"1":"GND"})
# ---- sheet 2: Pico, analyzer, the switches
PICO={1:"GP0",2:"GP1",3:"GND",4:"GP2",5:"GP3",6:"GP4",7:"GP5",8:"GND",9:"GP6",10:"GP7",11:"GP8",12:"GP9",13:"GND",14:"GP10",15:"GP11",16:"GP12",17:"GP13",18:"GND",19:"GP14",20:"GP15",
21:"GP16",22:"GP17",23:"GND",24:"GP18",25:"GP19",26:"GP20",27:"GP21",28:"GND",29:"GP22",30:"RUN",31:"GP26",32:"GP27",33:"AGND",34:"GP28",35:"VREF",36:"3V3OUT",37:"3V3EN",38:"GND",39:"VSYS",40:"VBUS"}
SEL={1:("SEL_LOOP_N","R50"),2:("SEL_I2C_N","R51"),19:("SEL_USB_N","R52"),20:("SEL_CAN_N","R53"),24:("SEL_FLASH_N","R54"),25:("SEL_IR_N","R55"),27:("RX_485_N","R56"),29:("RX_ETH_N","R57")}   # Pico pin: net, pull-up. Low = on; all on GP0-22, which take 3.3 V with the Pico unpowered
PN={14:"P_SCK",15:"P_CS_N",4:"P_MOSI",9:"HOST_MISO",26:"PICO_RST_N",21:"I2C_SDA",22:"I2C_SCL",5:"Q_MOSI1",6:"Q_MOSI2",7:"Q_MOSI3",10:"UO5",11:"UO6",12:"UO7",16:"P_UART_TX",17:"UO7",31:"RGB_BACK",34:"V_SENSE",**{k:n for k,(n,_) in SEL.items()}}
pp=[f"{k}:{PICO[k]}:P:L" for k in range(20,0,-1)]+[f"{k}:{PICO[k]}:P:R" for k in range(21,41)]
pads=[[k,-350,950-100*(k-1),66,66,40] for k in range(1,21)]+[[k,350,-950+100*(k-21),66,66,40] for k in range(21,41)]
add(2,id="A1",symbol={"name":"PICO2_SOCKET","designator":"A","pins":pp},footprint={"name":"PICO2_SOCKETS_2X20","designator":"A","pads":pads,"outline":[-413,-1004,413,1004]},name="PICO 2 (on sockets)",value="Pico 2",pinoutSource="EasyEDA library C41407547 (Raspberry Pi Pico 2)",
 pins={str(k):("GND" if PICO[k] in("GND","AGND") else PN.get(k,"NC")) for k in PICO})
for r,n in (("R42","SCK"),("R43","CS_N"),("R44","MOSI")): res(2,r,"33R","HOST_"+n,"P_"+n)
for k in(1,2,3): res(2,f"R{66+k}","100R",f"UI{4+k}",f"Q_MOSI{k}")
res(2,"R66","1k","UI3","P_UART_TX")
for n,r in SEL.values(): res(2,r,"10k","3V3",n)
res(2,"R63","100k","3V3","V_SENSE"); res(2,"R64","100k","V_SENSE","GND"); cap(2,"C13","100nF","V_SENSE")
# ---- sheet 3: the switches the Pico closes, analyzer
con(3,"J3","ANALYZER D0-D7",["UO1","UO2","UO3","UO4","UO5","UIO0","LA_D6","UO6","GND","GND"])
ic(3,"U13","SN74LVC1G3157DBVR","C10426",{1:"UIO1",2:"GND",3:"CANL",4:"LA_D6",5:"3V3",6:"SEL_CAN_N"}); cap(3,"C14","100nF")
def quad(i,c,ch):                 # 74CBTLV3125: channel = (enable, A, B); low = closed
    q={7:"GND",14:"3V3"}
    for (e,a,b),(oe,pa,pb) in zip(((1,2,3),(4,5,6),(10,9,8),(13,12,11)),ch): q[e]=oe; q[a]=pa; q[b]=pb
    ic(3,i,"74CBTLV3125PW,118","C456149",q); cap(3,c,"100nF")
quad("U10","C15",[("SEL_LOOP_N","UO1","UI3"),("SEL_LOOP_N","UO2","UI4"),("SEL_IR_N","UO1","IR_IN"),("SEL_IR_N","IR_OUT","UI7")])
quad("U11","C16",[("SEL_I2C_N","UIO0","I2C_SDA"),("SEL_I2C_N","UIO1","I2C_SCL"),("SEL_CAN_N","CANB_RXD","UIO1"),("SEL_CAN_N","CANA_RXD","UIO5")])
quad("U12","C17",[("SEL_USB_N","UIO0","USB_DM"),("SEL_USB_N","UIO1","USB_DP"),("SEL_USB_N","USB_PU","USB_DM"),("SEL_FLASH_N","UO4","FL_CS")])
# ---- sheet 4: CAN, RS-485
for u,rt,c,tx,n in (("U1","R1","C1","UIO7","CANA"),("U2","R3","C2","UIO2","CANB")):
    ic(4,u,"SN65HVD230DR","C12084",{1:tx,2:"GND",3:"3V3",4:n+"_RXD",5:"NC",6:"CANL",7:"CANH",8:"GND"}); cap(4,c,"100nF"); res(4,rt,"120R","CANH","CANL")
ic(4,"U3","MAX3485ESA+T","C18148",{1:"UI5",2:"RX_485_N",3:"UIO3",4:"UO1",5:"GND",6:"RS485_A",7:"RS485_B",8:"3V3"}); cap(4,"C3","100nF")
res(4,"R5","4.7k","UIO3","GND"); res(4,"R6","120R","RS485_A","RS485_B"); res(4,"R7","560R","3V3","RS485_A"); res(4,"R8","560R","RS485_B","GND")
ic(4,"U9","MAX3485ESA+T","C18148",{1:"UI4",2:"RX_485_N",3:"GND",4:"GND",5:"GND",6:"RS485_A",7:"RS485_B",8:"3V3"}); cap(4,"C18","100nF")
# ---- sheet 5: Ethernet, I2C, USB, flash (47R of UIO4/5 and 33R of UIO0/1 are the series resistors on sheet 1)
ic(5,"J7","HR911105A_C12074","C12074",{1:"ETH_P1",2:"ETH_P2",3:"ETH_P3",6:"UIO5",**{k:"NC" for k in(4,5,7,8,9,10,11,12,"SH1","SH2")}})
cap(5,"C5","100nF","UIO4","ETH_P3"); res(5,"R11","100R","ETH_P1","ETH_P2")
ic(5,"U4","MAX3485ESA+T","C18148",{1:"UI4",2:"RX_ETH_N",3:"GND",4:"GND",5:"GND",6:"ETH_P1",7:"ETH_P2",8:"3V3"}); cap(5,"C4","100nF")
for r,a,b in(("D2","ETH_P1","ETH_P2"),("D3","ETH_P3","UIO5")): ic(5,r,"PESD5V0U2BT,215","C85399",{1:a,2:b,3:"GND"})
ic(5,"U5","AT24C02C-SSHM-T","C6203",{1:"3V3",2:"3V3",3:"3V3",4:"GND",5:"I2C_SDA",6:"I2C_SCL",7:"GND",8:"3V3"})      # address 0x57: the Pico plays 0x50
res(5,"R12","4.7k","3V3","I2C_SDA"); res(5,"R13","4.7k","3V3","I2C_SCL"); cap(5,"C6","100nF")
ic(5,"J8","921-111A1010D10200","C46392",{1:"NC",2:"USB_DM",3:"USB_DP",4:"GND",5:"GND",6:"GND"})
res(5,"R16","1.5k","3V3","USB_PU"); res(5,"R17","1k","USB_DP","GND")
ic(5,"D1","USBLC6-2SC6","C7519",{1:"USB_DM",6:"USB_DM",3:"USB_DP",4:"USB_DP",2:"GND",5:"3V3"})
ic(5,"U6","W25Q128JVSIQ","C97521",{1:"FL_CS",2:"UI6",3:"3V3",4:"GND",5:"UO2",6:"UO3",7:"3V3",8:"3V3"}); res(5,"R18","10k","3V3","FL_CS"); cap(5,"C7","100nF")
# ---- sheet 6: expansion with ESD, infrared, 1-Wire, RGB LED
EXP=["UO1","UO2","3V3","GND","UI4","GND","UI5","UI6","UO4","UI7","UO5","UO6","UIO6","UO7","GND","GND","GND","GND","UO3","GND","UIO3","GND","3V3","GND","UI3","GND","UIO0","UIO4","UIO2","UIO7","UIO1","UIO5"]   # column for column in line with the FPGA header, 10 grounds
add(6,id="J2",symbol={"name":"EXPANSION_2X16","designator":"J","pins":two_col({i+1:n for i,n in enumerate(EXP)})},footprint=zig("HEADER_2X16_ZIGZAG",32),name="EXPANSION - 3.3 V ONLY",value="2x16 header",pins={str(i+1):n for i,n in enumerate(EXP)})
sig=["UO1","UO2","UI5","UI4","UO4","UI6","UI7","UO5","UO6","UIO6","UO3","UO7","UIO3","UI3","UIO4","UIO0","UIO2","UIO7","UIO5","UIO1"]
for k in range(5): a=sig[4*k:4*k+4]; ic(6,f"D{4+k}","SRV05-4.TCT","C13612",{1:a[0],3:a[1],4:a[2],6:a[3],2:"GND",5:"3V3"})
res(6,"R46","1k","IR_IN","IR_B"); res(6,"R70","10k","IR_B","GND"); ic(6,"Q1","MMBT3904","C461745",{1:"IR_B",2:"GND",3:"IR_K"})
res(6,"R47","47R","3V3","IR_A"); ic(6,"D9","IR333-A","C264290",{1:"IR_A",2:"IR_K"})
ic(6,"U7","TSOP38238","C141632",{1:"IR_OUT",2:"GND",3:"3V3"}); cap(6,"C9","100nF")
add(6,id="U8",symbol={"name":"DS18B20","designator":"U","pins":["3:VDD:P:L","2:DQ:P:L","1:GND:P:L"]},footprint={"name":"TO92_WIDE","designator":"U","pads":[[1,-100,0,70,70,40],[2,0,0,70,70,40],[3,100,0,70,70,40]],"outline":[-145,-60,145,100]},name="DS18B20",value="DS18B20",pinoutSource="EasyEDA library C5451632: 1 GND, 2 DQ, 3 VDD",pins={"1":"GND","2":"UIO6","3":"3V3"}); res(6,"R48","4.7k","3V3","UIO6"); cap(6,"C10","100nF")
ic(6,"D10","WS2812B-V6","C52917433",{1:"3V3",2:"RGB_OUT",3:"GND",4:"UO6"}); res(6,"R65","10k","RGB_OUT","RGB_BACK"); cap(6,"C11","100nF")
for k in range(1,5): add(1,id=f"H{k}",symbol={"name":"SUPPORT_HOLE","designator":"H","pins":["1:NC:P:L"]},footprint={"name":"HOLE_M2_5","designator":"H","pads":[[1,0,0,136,136,118]],"outline":[-105,-105,105,105]},name="M2.5 SCREW",value="M2.5",pins={"1":"NC"})
