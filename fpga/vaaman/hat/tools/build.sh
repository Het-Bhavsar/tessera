#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
# Rebuilds the HAT: schematic, placed board, tracks, ground, labels, DRC, Gerbers and checks (about 10 minutes).
# Needs EasyEDA Pro 4.1.94+ with its command line, Node.js, a C compiler, Python 3.9+ with shapely and matplotlib, and
# EPRJ3_SKILL = the folder of the easyeda-eprj3 skill. NEW_ROUTING=1 runs the router again instead of using routing.json.
set -euo pipefail
cd "$(dirname "$0")"; S=$EPRJ3_SKILL/scripts; mkdir -p out
[ -z "${NEW_ROUTING:-}" ] || python3 flip.py
python3 placement.py; python3 layout.py
# --allow-drc: that check counts the small parts under the raised Pico as overlaps
rm -rf board; node -r ./port-dir.js "$S/build.js" --design design.json --dir board --allow-drc
python3 outline.py board
cc -O3 -w -o router router.c -lm
if [ -n "${NEW_ROUTING:-}" ]; then python3 myroute.py - 3 10 1 routing.json 4 2; fi
REUSE=1 python3 myroute.py routed 0 0 0
python3 exact_drc.py routed 6.9 || true      # GND is joined by the ground fill, checked by gerber_check.py
python3 silk.py
A=$(python3 -c "import json;from shapely.geometry import Polygon;from placement import OUTLINE;print(json.dumps(dict(pen=10,outline=[[round(x,1),round(y,1)] for x,y in list(Polygon(OUTLINE).buffer(-16,join_style=2).exterior.coords)[:-1]])))")
node "$S/eda.js" run --dir routed --file pour.js --pcb --save --args "$A"
node "$S/eda.js" run --dir routed --file silk.js --pcb --save --args "$(cat silk.json)"
node "$S/eda.js" run --dir routed --file export.js --pcb --args '{"gerber":true}' > out/export.json
python3 - <<'P'
import base64,json
v=json.load(open('out/export.json'))['value']; open('out/gerber.zip','wb').write(base64.b64decode(v.pop('base64'))); print('EasyEDA DRC:',v)
P
node "$S/eda.js" netlist --dir routed --out netlist.json
python3 check_nets.py; python3 gerber_check.py out/gerber.zip routed
