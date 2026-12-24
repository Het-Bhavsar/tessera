#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Tessera authors
# SPDX-License-Identifier: Apache-2.0
# Rebuilds the HAT: schematic, placed board, tracks, ground, labels, DRC, Gerbers and checks (about 20 minutes).
# Needs EasyEDA Pro 4.1.94+ with its command line, Node.js, a C compiler, Python 3.9+ with shapely, and
# EPRJ3_SKILL = the folder of the easyeda-eprj3 skill. NEW_ROUTING=1 runs the router again instead of using routing.json.
set -euo pipefail
cd "$(dirname "$0")"; S=$EPRJ3_SKILL/scripts; mkdir -p out
python3 - <<'P'
import json
from circuit import parts
json.dump({"name":"tessera-hat","powers":{"3V3":"up","GND":"down"},"parts":[p for p in parts if p['id'][0]!='H'],"board":{"width":3900,"height":3900,"layers":2}},open('out/parts.json','w'))
P
node "$S/build.js" --design out/parts.json --dir out/x --geometry > out/geometry.json; cp out/geometry.json geometry.json
python3 placement.py; python3 layout.py
rm -rf board; node -r ./port-dir.js "$S/build.js" --design design.json --dir board
cc -O3 -w -o router router.c -lm
if [ -n "${NEW_ROUTING:-}" ]; then python3 myroute.py routed 2.2 30 0.5 routing.json 10 3; else REUSE=1 python3 myroute.py routed 0 0 0; fi
python3 exact_drc.py routed 6.9 || true      # GND is joined by the ground fill, checked by gerber_check.py
python3 silk.py
node "$S/eda.js" run --dir routed --file pour.js --pcb --save --args '{"w":3900,"h":3900}'
node "$S/eda.js" run --dir routed --file silk.js --pcb --save --args "$(cat silk.json)"
node "$S/eda.js" run --dir routed --file export.js --pcb --args '{"gerber":true}' > out/export.json
python3 - <<'P'
import base64,json
v=json.load(open('out/export.json'))['value']; open('out/gerber.zip','wb').write(base64.b64decode(v.pop('base64'))); print('EasyEDA DRC:',v)
P
node "$S/eda.js" netlist --dir routed --out netlist.json
python3 check_nets.py; python3 check_vaaman.py; python3 gerber_check.py out/gerber.zip routed
