// SPDX-FileCopyrightText: 2026 Tessera authors
// SPDX-License-Identifier: Apache-2.0
for (let i = 0; i < 40; i++) { try { if ((await eda.pcb_PrimitiveComponent.getAll()).length > 100) break; } catch (e) {} await new Promise(r => setTimeout(r, 1000)); }
const o = { refs: 0, hidden: 0, texts: 0, err: [] };
const refs = Object.fromEntries(__args.refs.map(r => [r.ref, r])), hide = new Set(__args.hide);
for (const a of await eda.pcb_PrimitiveAttribute.getAll()) {
  if (a.getState_Key() !== 'Designator') continue;
  const v = a.getState_Value(), r = refs[v];
  try {
    if (r) { await eda.pcb_PrimitiveAttribute.modify(a.getState_PrimitiveId(), { x: r.x, y: r.y, rotation: r.rot, alignMode: 5, fontSize: r.size, lineWidth: 6.5, valueVisible: true, keyVisible: false }); o.refs++; }
    else if (hide.has(v)) { await eda.pcb_PrimitiveAttribute.modify(a.getState_PrimitiveId(), { valueVisible: false, keyVisible: false }); o.hidden++; }
  } catch (e) { o.err.push(v + ': ' + e.message); }
}
for (const t of __args.texts) { try { await eda.pcb_PrimitiveString.create(3, t.x, t.y, t.text, 'default', t.size, t.size > 60 ? 10 : 6.5, 5, t.rot, false, 0, false, false); o.texts++; } catch (e) { o.err.push(t.text + ': ' + e.message); } }
return o;
