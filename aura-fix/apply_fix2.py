"""AURA ERP cosmetic patch 2: (1) 'Apply' button on every date-range filter, (2) Order Approval details open directly
under the clicked row (buttons right below), rest of the list continues after them, (3) numbered rows.
Run from the folder that contains 'backend' and 'frontend'."""
import pathlib, re, sys

root = pathlib.Path(".").resolve()
ui = root / "frontend" / "src" / "ui.jsx"
oa = root / "frontend" / "src" / "pages" / "OrderApprovals.jsx"
for p in (ui, oa):
    if not p.exists():
        sys.exit(f"Not found: {p}\nRun this script from the folder that contains 'backend' and 'frontend'.")

NEW_FILTER = '''export function DateFilter({ value, onChange }) {
  // Edits are held in a draft; nothing is searched until the user presses Apply.
  const [d, setD] = React.useState(value);
  React.useEffect(() => { setD(value); }, [value]);
  const set = (patch) => setD({ ...d, ...patch });
  const apply = () => onChange(d);
  const clear = () => { setD(NO_DATES); onChange(NO_DATES); };
  // month / year are shortcuts: picking one clears the exact range so the filter is never ambiguous
  return (
    <div className="row datefilter">
      <div><label>From</label><input type="date" value={d.from || ''} onChange={(e) => set({ from: e.target.value, month: '', year: '' })} /></div>
      <div><label>To</label><input type="date" value={d.to || ''} onChange={(e) => set({ to: e.target.value, month: '', year: '' })} /></div>
      <div><label>Month</label><input type="month" value={d.month || ''} onChange={(e) => set({ month: e.target.value, year: '', from: '', to: '' })} /></div>
      <div><label>Year</label><input type="number" min="2000" max="2100" placeholder="YYYY" style={{ width: 90 }} value={d.year || ''} onChange={(e) => set({ year: e.target.value, month: '', from: '', to: '' })} /></div>
      <button className="sm" onClick={apply}>Apply</button>
      <button className="sec sm" onClick={clear}>Clear dates</button>
    </div>
  );
}
'''

pending = []

# ---- ui.jsx
t = ui.read_text(encoding="utf-8")
if "const apply = () => onChange(d);" in t:
    print("SKIP (already applied): ui.jsx")
else:
    pat = re.compile(r"export function DateFilter\(\{ value, onChange \}\) \{.*?\n\}\n(?=export const NO_DATES)", re.S)
    if len(pat.findall(t)) != 1:
        sys.exit("STOPPED - nothing was changed. Could not find DateFilter in ui.jsx.")
    pending.append((ui, pat.sub(lambda m: NEW_FILTER, t)))

# ---- OrderApprovals.jsx
t = oa.read_text(encoding="utf-8")
if "React.Fragment key={r.id}" in t:
    print("SKIP (already applied): OrderApprovals.jsx")
else:
    pairs = [
        ("import React, { useEffect, useState } from 'react';", "import React, { useEffect, useRef, useState } from 'react';"),
        ("  const can = (...r) => isAdmin || r.includes(me.role);\n  const [lines, setLines]",
         "  const can = (...r) => isAdmin || r.includes(me.role);\n  const box = useRef(null);   // bring the opened case into view\n  useEffect(() => { if (box.current) box.current.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); }, []);\n  const [lines, setLines]"),
        ('    <div className="card flat">\n      <h3>{o.number} · {o.customer_name}', '    <div className="card flat" ref={box}>\n      <h3>{o.number} · {o.customer_name}'),
        ("<thead><tr><th>Form no.</th>", "<thead><tr><th>No.</th><th>Form no.</th>"),
        ("{displayRows.map((r) => <tr key={r.id}><td>{r.number}</td>", "{displayRows.map((r, n) => <React.Fragment key={r.id}><tr><td>{n + 1}</td><td>{r.number}</td>"),
        ('<td><button className="sm" onClick={() => setSel(r.id)}>Open</button></td></tr>)}{displayRows.length === 0 && <tr><td colSpan={7} className="muted">',
         '<td><button className="sm" onClick={() => setSel(sel === r.id ? null : r.id)}>{sel === r.id ? \'Close\' : \'Open\'}</button></td></tr>\n'
         '          {sel === r.id && <tr><td colSpan={8} style={{ padding: 0 }}><Detail key={r.id} o={r} me={me} reload={load} distributors={distributors} dprods={dprods} setTab={setTab} /></td></tr>}</React.Fragment>)}'
         '{displayRows.length === 0 && <tr><td colSpan={8} className="muted">'),
        ("\n      {current && <Detail key={current.id} o={current} me={me} reload={load} distributors={distributors} dprods={dprods} setTab={setTab} />}", ""),
    ]
    for old, new in pairs:
        if t.count(old) != 1:
            sys.exit(f"STOPPED - nothing was changed. Could not find expected code in OrderApprovals.jsx:\n{old[:110]}")
        t = t.replace(old, new)
    pending.append((oa, t))

for path, text in pending:
    path.write_text(text, encoding="utf-8")
    print("patched:", path.name)
print("\nDone. Restart 'npm run dev' (or run 'npm run build'), then press Ctrl+Shift+R in the browser.")
