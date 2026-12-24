// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
for (let i = 0; i < 40; i++) { try { if ((await eda.pcb_PrimitiveComponent.getAll()).length > 100) break; } catch (e) {} await new Promise(r => setTimeout(r, 1000)); }
const o = [], P = __args.outline;   // board outline, already pulled in by 16 mil
for (const layer of [1, 2]) {
  const poly = eda.pcb_MathPolygon.createPolygon([P[0][0], P[0][1], 'L', ...P.slice(1).flat(), P[0][0], P[0][1]]);
  const p = await eda.pcb_PrimitivePour.create('GND', layer, poly, 'solid', false, 'GND ' + layer, 5, __args.pen || 8, false);
  await new Promise(r => setTimeout(r, 800));
  o.push({ layer, filled: !!(await (await eda.pcb_PrimitivePour.get(p.getState_PrimitiveId())).rebuildCopperRegion()) });
}
return { pours: o, lines: (await eda.pcb_PrimitiveLine.getAll()).length, vias: (await eda.pcb_PrimitiveVia.getAll()).length };
