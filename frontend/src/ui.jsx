// Small shared UI pieces: icons, KPI cards, status badges, page header. Keeps every page visually consistent.
import React from 'react';

// Minimal inline SVG icon set (no extra npm package needed).
const PATHS = {
  grid: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  cart: 'M3 4h2l2.4 10.5a2 2 0 0 0 2 1.5h7.7a2 2 0 0 0 2-1.5L21 8H6M10 20.5h.01M17 20.5h.01',
  bag: 'M6 7h12l1 13H5zM9 7a3 3 0 0 1 6 0',
  wallet: 'M3 7h16a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 7l12-3v3M16 13h2',
  chart: 'M4 20V10M10 20V4M16 20v-7M22 20H2',
  users: 'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM22 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8',
  cog: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z',
  chevron: 'M6 9l6 6 6-6',
  menu: 'M3 6h18M3 12h18M3 18h18',
  search: 'M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM21 21l-4.3-4.3',
  logout: 'M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9',
  user: 'M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z',
};
export const Icon = ({ name, size = 18 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={PATHS[name] || PATHS.grid} />
  </svg>
);

// Coloured KPI card like the HRM dashboard reference. tone: blue | green | red | purple | teal | indigo | amber | pink
export const Kpi = ({ title, value, sub, tone = 'blue', icon = 'grid' }) => (
  <div className={`kpi-card tone-${tone}`}>
    <div className="kpi-top"><span>{title}</span><Icon name={icon} size={16} /></div>
    <div className="kpi-val">{value}</div>
    {sub && <div className="kpi-sub">{sub}</div>}
  </div>
);

// Status badge: colour comes from the status text (see index.css .badge.b-*)
export const Badge = ({ v, label }) => <span className={`badge b-${String(v || '').toLowerCase()}`}>{label || String(v || '').replace(/_/g, ' ')}</span>;

export const PageHeader = ({ title, children, sub }) => (
  <div className="page-head">
    <div><h1>{title}</h1>{sub && <p className="muted">{sub}</p>}</div>
    <div className="row">{children}</div>
  </div>
);

export const Empty = ({ children = 'Nothing to show.' }) => <p className="muted" style={{ padding: '14px 4px' }}>{children}</p>;

// ---- Date / month / year filter used on every list and report (backend: erp/filters.py) ----
// value = { from, to, month, year }  (all strings, '' = not set).  Call cleanParams(value) to build API params.
export const cleanParams = (o) => Object.fromEntries(Object.entries(o || {}).filter(([, v]) => v !== '' && v != null));
export function DateFilter({ value, onChange }) {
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
export const NO_DATES = { from: '', to: '', month: '', year: '' };

// ---- Collapsible section (Pending / Completed ...). Native <details>, so it works with no extra code. ----
export const Collapsible = ({ title, count, tone = 'blue', defaultOpen = false, children }) => (
  <details className="collapse" open={defaultOpen}>
    <summary><span>{title}</span><span className={`count-pill pill-${tone}`}>{count}</span></summary>
    <div className="collapse-body">{children}</div>
  </details>
);
