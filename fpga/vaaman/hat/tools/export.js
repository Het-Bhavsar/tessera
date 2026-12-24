// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
for (let i = 0; i < 40; i++) { try { const c = await eda.pcb_PrimitiveComponent.getAll(); await eda.pcb_PrimitiveLine.getAll(); if (c.length > 100) break; } catch (e) {} await new Promise(r => setTimeout(r, 1000)); }
const out = { poured: (await eda.pcb_PrimitivePoured.getAll()).length, vias: (await eda.pcb_PrimitiveVia.getAll()).length };
const d = await eda.pcb_Drc.check(true, false, true);
out.drcGroups = d.map(g => ({ name: g.name, sub: (g.list || []).map(s => ({ name: s.name, n: (s.list || []).length, ex: (s.list || []).slice(0, 12).map(e => [e.obj1 && e.obj1.typeName + e.obj1.suffix, e.obj2 && e.obj2.typeName + e.obj2.suffix, e.explanation && e.explanation.param && [e.explanation.param.minDistance, e.explanation.param.shouldBe].join(' '), e.errData && e.errData.position]) })) }));
if (__args.gerber) {
  const g = await eda.pcb_ManufactureData.getGerberFile('tessera-hat'); const b = new Uint8Array(await g.arrayBuffer());
  let s = ''; for (let i = 0; i < b.length; i += 32768) s += String.fromCharCode.apply(null, b.subarray(i, i + 32768)); out.base64 = btoa(s);
}
return out;
