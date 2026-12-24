// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
// node -r ./port-dir.js build.js ... : the builder always draws port bodies to the right; turn those listed in portdirs.json
const path = require('path'), fs = require('fs');
const E = require(path.join(process.env.EPRJ3_SKILL, 'scripts/lib/eprj3.js'));
const dirs = JSON.parse(fs.readFileSync(path.join(__dirname, 'portdirs.json')));
const orig = E.portComponentBlock;
E.portComponentBlock = v => orig({ ...v, dir: dirs[`${v.net}@${v.x},${v.y}`] || v.dir });
