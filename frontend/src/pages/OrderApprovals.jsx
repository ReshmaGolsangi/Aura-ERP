// OAF queue: Sales submits -> PURCHASE verifies (distributor + cost) -> ACCOUNTS approves/holds/rejects
//   -> PURCHASE raises distributor PO(s): a separate step that can be repeated (several POs per OAF, partial quantities).
// Stock increases on distributor invoice receipt and decreases on customer tax invoice issuance.
import React, { useEffect, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import api, { dmy, errText, inr, today } from '../api';
import { Badge, DateFilter, NO_DATES, PageHeader, cleanParams } from '../ui.jsx';

const FLOW = [['DRAFT', 'Sales prepares'], ['PENDING_PURCHASE', 'Purchase verifies'], ['PENDING_ACCOUNTS', 'Accounts approves'], ['APPROVED', 'Purchase raises PO(s)']];
const SALES = ['SALES', 'SALES_MANAGER'];
// Which queue tab an order belongs to (Purchase sees three: verify / POs to raise / PO raised).
const bucket = (o) => (o.status === 'PENDING_PURCHASE' ? 'VERIFY'
  : ['APPROVED', 'PURCHASE_ORDER_RAISED'].includes(o.status) ? (o.po_pending ? 'TO_RAISE' : 'RAISED') : o.status);

function Steps({ status }) {
  const idx = { DRAFT: 0, PENDING_PURCHASE: 1, PENDING_ACCOUNTS: 2, ON_HOLD: 2, APPROVED: 3, PURCHASE_ORDER_RAISED: 4 }[status] ?? -1;
  const bad = ['REJECTED', 'STOPPED'].includes(status);
  return (
    <div className="steps">
      {FLOW.map(([k, l], i) => <span key={k} className={`step ${!bad && i < idx ? 'done' : ''} ${!bad && i === idx ? 'now' : ''}`}>{i + 1}. {l}</span>)}
      {status === 'ON_HOLD' && <span className="step bad">On hold by Accounts</span>}
      {bad && <span className="step bad">{status === 'REJECTED' ? 'Rejected' : 'Stopped by Super Admin'}</span>}
    </div>
  );
}

function Detail({ o, me, reload, distributors, dprods, setTab }) {
  const isAdmin = me.role === 'ADMIN';
  const can = (...r) => isAdmin || r.includes(me.role);
  const box = useRef(null);   // bring the opened case into view
  useEffect(() => { if (box.current) box.current.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); }, []);
  const [lines, setLines] = useState(o.items.map((i) => ({ id: i.id, distributor: i.distributor || '', cost_rate: i.cost_rate })));
  const [remarks, setRemarks] = useState('');
  const [credit, setCredit] = useState(o.credit_days);
  const [terms, setTerms] = useState(o.payment_terms || '');
  const [holdUntil, setHoldUntil] = useState(o.accounts_hold_until || today());
  const [holdReason, setHoldReason] = useState('');
  const [err, setErr] = useState('');
  // PO raising: quantity to place NOW per line (defaults to everything still unplaced) + optional distributor / cost override
  const poDefaults = () => o.items.filter((i) => i.is_stock_item).map((i) => ({ id: i.id, qty: Number(i.po_pending_qty), distributor: i.distributor || '', cost_rate: i.cost_rate }));
  const [poLines, setPoLines] = useState(poDefaults());
  useEffect(() => { setPoLines(poDefaults()); }, [o.id, o.status, o.po_pending]);
  const setPo = (id, patch) => setPoLines(poLines.map((l) => (l.id === id ? { ...l, ...patch } : l)));
  useEffect(() => { setLines(o.items.map((i) => ({ id: i.id, distributor: i.distributor || '', cost_rate: i.cost_rate }))); setCredit(o.credit_days); setTerms(o.payment_terms || ''); setHoldUntil(o.accounts_hold_until || today()); setHoldReason(o.accounts_hold_reason || ''); setErr(''); }, [o.id, o.status]);

  const act = async (path, body = {}) => {
    setErr('');
    try {
      const r = await api.post(`orders/${o.id}/${path}/`, body);
      // Move the user to the queue the order has just entered / stay where the work continues.
      const next = {
        submit: me.role === 'ADMIN' ? 'VERIFY' : undefined,
        purchase_verify: me.role === 'ADMIN' ? 'PENDING_ACCOUNTS' : undefined,
        accounts_approve: me.role === 'ADMIN' ? 'TO_RAISE' : undefined,
        accounts_hold: 'ON_HOLD', accounts_resume_hold: 'PENDING_ACCOUNTS',
        raise_pos: r.data.po_pending ? 'TO_RAISE' : 'RAISED',
      }[path];
      if (next) setTab(next);
      if (path === 'submit') window.alert('Submitted to Purchase for verification. It is removed from the Sales queue.');
      if (path === 'raise_pos') window.alert(`Distributor PO(s) created: ${r.data.created_pos.map((p) => p.number).join(', ')}`);
      await reload();
    } catch (e) { setErr(errText(e)); }
  };
  const ask = (msg, path) => { const reason = window.prompt(msg); if (reason) act(path, { reason }); };
  const setLine = (id, patch) => setLines(lines.map((l) => (l.id === id ? { ...l, ...patch } : l)));
  const pickDist = (it, dist) => {
    const dp = dprods.find((x) => String(x.distributor) === String(dist) && x.product === it.product);
    setLine(it.id, { distributor: dist, ...(dp ? { cost_rate: dp.cost_price } : {}) });
  };
  const editingPurchase = o.status === 'PENDING_PURCHASE' && can('PURCHASE_MANAGER');
  const raisingPo = ['APPROVED', 'PURCHASE_ORDER_RAISED'].includes(o.status) && o.po_pending && can('PURCHASE_MANAGER');
  const accountsReview = o.status === 'PENDING_ACCOUNTS' && can('ACCOUNTS');
  const accountsHold = o.status === 'ON_HOLD' && can('ACCOUNTS');
  const cost = (it) => Number(it.cost_rate) * Number(it.qty);
  const marginTotal = o.items.reduce((a, i) => a + Number(i.taxable) - cost(i), 0);

  return (
    <div className="card flat" ref={box}>
      <h3>{o.number} · {o.customer_name} <Badge v={o.status} label={o.status_label} /></h3>
      <Steps status={o.status} />
      <p className="muted">Quotation {o.quotation_number} · Customer PO <b>{o.customer_po_number}</b> {dmy(o.customer_po_date)} · Project: {o.project || '-'} · Credit days: {o.credit_days} · Prepared by {o.prepared_by_name} (sales owner {o.owner_name})</p>
      {o.purchase_checked_by_name && <p className="muted">Purchase verified by <b>{o.purchase_checked_by_name}</b> {o.purchase_remarks && `– ${o.purchase_remarks}`}</p>}
      {o.accounts_approved_by_name && <p className="muted">Accounts approved by <b>{o.accounts_approved_by_name}</b> {o.accounts_remarks && `– ${o.accounts_remarks}`}</p>}
      {o.status === 'ON_HOLD' && <p className="err">On hold by Accounts until <b>{dmy(o.accounts_hold_until)}</b>{o.accounts_hold_reason ? `: ${o.accounts_hold_reason}` : ''}</p>}
      {o.status === 'REJECTED' && <p className="err">Rejected: {o.rejection_reason}</p>}
      {o.status === 'STOPPED' && <p className="err">Stopped by {o.stopped_by_name}: {o.stop_reason}</p>}

      <div className="tablewrap"><table>
        <thead><tr><th>Item</th><th className="num">Qty</th><th className="num">Sell rate</th><th className="num">Disc %</th><th className="num">Sell (ex-GST)</th><th>Distributor</th><th className="num">Cost rate</th>
          {can('PURCHASE_MANAGER', 'ACCOUNTS') && <th className="num">Margin</th>}<th className="num">On POs</th><th className="num">Received</th><th className="num">Invoiced</th></tr></thead>
        <tbody>{o.items.map((it) => {
          const ln = lines.find((l) => l.id === it.id) || {};
          return (
            <tr key={it.id}>
              <td>{it.description}<div className="muted">{it.product_code || 'service / custom'} · HSN {it.hsn_sac || '-'} · GST {it.gst_percent}%</div></td>
              <td className="num">{Number(it.qty)}</td><td className="num">{inr(it.rate)}</td><td className="num">{Number(it.discount_percent)}</td><td className="num">{inr(it.taxable)}</td>
              <td style={{ minWidth: 170 }}>{editingPurchase
                ? <select value={ln.distributor} onChange={(e) => pickDist(it, e.target.value)}><option value="">-- select --</option>{distributors.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select>
                : it.distributor_name || '-'}</td>
              <td className="num" style={{ minWidth: 110 }}>{editingPurchase
                ? <input type="number" step="any" value={ln.cost_rate} onChange={(e) => setLine(it.id, { cost_rate: e.target.value })} />
                : (can('PURCHASE_MANAGER', 'ACCOUNTS') ? inr(it.cost_rate) : '-')}</td>
              {can('PURCHASE_MANAGER', 'ACCOUNTS') && <td className="num">{inr(Number(it.taxable) - (editingPurchase ? Number(ln.cost_rate || 0) * Number(it.qty) : cost(it)))}</td>}
              <td className="num">{it.is_stock_item ? Number(it.po_qty) : '–'}</td><td className="num">{it.is_stock_item ? Number(it.received_qty) : '–'}</td><td className="num">{Number(it.invoiced_qty)}</td>
            </tr>);
        })}
          <tr className="tot"><td colSpan={4}>Total</td><td className="num">{inr(o.subtotal)}</td><td colSpan={can('PURCHASE_MANAGER', 'ACCOUNTS') ? 2 : 1} />{can('PURCHASE_MANAGER', 'ACCOUNTS') && <td className="num">{inr(marginTotal)}</td>}<td colSpan={3} className="muted">GST {inr(o.tax_total)} · Grand total {inr(o.grand_total)}</td></tr>
        </tbody></table></div>

      {o.purchase_orders.length > 0 && <p style={{ marginTop: 10 }}>Distributor PO(s) raised from this OAF: {o.purchase_orders.map((p) => <span key={p.id} style={{ marginRight: 8 }}><b>{p.number}</b> ({p.distributor}) <Badge v={p.status} /></span>)}</p>}

      {raisingPo && (
        <div className="card flat" style={{ marginTop: 10 }}>
          <h3>Raise distributor PO(s)</h3>
          <p className="muted">Enter the quantity to place now. One PO is created per distributor. You can come back and raise more POs for the rest.</p>
          <div className="tablewrap"><table><thead><tr><th>Item</th><th className="num">Ordered</th><th className="num">Already on POs</th><th className="num">Still to place</th><th className="num">Place now</th><th>Distributor</th><th className="num">Cost rate</th></tr></thead>
            <tbody>{o.items.filter((i) => i.is_stock_item && Number(i.po_pending_qty) > 0).map((it) => {
              const pl = poLines.find((l) => l.id === it.id) || {};
              return (<tr key={it.id}><td>{it.description}</td><td className="num">{Number(it.qty)}</td><td className="num">{Number(it.po_qty)}</td><td className="num">{Number(it.po_pending_qty)}</td>
                <td style={{ width: 110 }}><input type="number" step="any" min="0" max={Number(it.po_pending_qty)} value={pl.qty} onChange={(e) => setPo(it.id, { qty: e.target.value })} /></td>
                <td style={{ minWidth: 170 }}><select value={pl.distributor} onChange={(e) => setPo(it.id, { distributor: e.target.value })}>{distributors.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></td>
                <td style={{ width: 110 }}><input type="number" step="any" value={pl.cost_rate} onChange={(e) => setPo(it.id, { cost_rate: e.target.value })} /></td></tr>);
            })}</tbody></table></div>
        </div>)}
      {editingPurchase && <div style={{ marginTop: 10 }}><label>Purchase remarks</label><input value={remarks} onChange={(e) => setRemarks(e.target.value)} /></div>}
      {accountsReview && (
        <div className="grid" style={{ marginTop: 10 }}>
          <div><label>Credit days (invoice due = invoice date + days)</label><input type="number" value={credit} onChange={(e) => setCredit(e.target.value)} /></div>
          <div><label>Payment terms</label><input value={terms} onChange={(e) => setTerms(e.target.value)} /></div>
          <div><label>Accounts remarks</label><input value={remarks} onChange={(e) => setRemarks(e.target.value)} /></div>
          <div><label>Hold until date</label><input type="date" value={holdUntil} onChange={(e) => setHoldUntil(e.target.value)} /></div>
          <div><label>Hold reason (if placing on hold)</label><input value={holdReason} onChange={(e) => setHoldReason(e.target.value)} /></div>
        </div>)}
      {accountsHold && <div className="grid" style={{ marginTop: 10 }}><div><label>Hold until</label><input type="date" value={holdUntil} onChange={(e) => setHoldUntil(e.target.value)} /></div><div><label>Reason</label><input value={holdReason} onChange={(e) => setHoldReason(e.target.value)} /></div></div>}

      <p className="err">{err}</p>
      <div className="btns">
        {o.status === 'DRAFT' && can(...SALES) && <><button onClick={() => act('submit')}>Submit to Purchase for verification</button>
          <button className="del" onClick={async () => { if (window.confirm('Delete this draft?')) { await api.delete(`orders/${o.id}/`); reload(true); } }}>Delete draft</button></>}
        {editingPurchase && <><button onClick={() => act('purchase_verify', { items: lines, remarks })}>Verify &amp; send to Accounts</button>
          <button className="del" onClick={() => ask('Reason for rejecting?', 'reject')}>Reject</button></>}
        {raisingPo && <button onClick={() => act('raise_pos', { lines: poLines.filter((l) => Number(l.qty) > 0).map((l) => ({ id: l.id, qty: l.qty, distributor: l.distributor, cost_rate: l.cost_rate })) })}>Raise Distributor PO(s) for the quantities above</button>}
        {accountsReview && <><button onClick={() => act('accounts_approve', { credit_days: credit, payment_terms: terms, remarks })}>Approve (release to Purchase for POs)</button>
          <button className="warn" onClick={() => act('accounts_hold', { hold_until: holdUntil, reason: holdReason })}>Put on Hold until date</button>
          <button className="del" onClick={() => ask('Reason for rejecting?', 'reject')}>Reject</button></>}
        {accountsHold && <button onClick={() => act('accounts_resume_hold')}>Release hold to Accounts</button>}
        {o.status === 'REJECTED' && can(...SALES) && <button onClick={() => act('reopen')}>Re-open as draft</button>}
        {isAdmin && !['STOPPED', 'REJECTED'].includes(o.status) && <button className="warn" onClick={() => ask('Reason for STOPPING this order?', 'stop')}>Stop order (Super Admin)</button>}
        {isAdmin && o.status === 'STOPPED' && <button onClick={() => act('resume')}>Resume order</button>}
      </div>
    </div>
  );
}

export default function OrderApprovals({ me }) {
  const [params, setParams] = useSearchParams();
  const [rows, setRows] = useState([]);
  const [sel, setSel] = useState(null);
  const [distributors, setDistributors] = useState([]);
  const [dprods, setDprods] = useState([]);
  const [won, setWon] = useState([]);
  const [form, setForm] = useState(null);
  const [err, setErr] = useState('');
  const isSales = me.role === 'ADMIN' || ['SALES', 'SALES_MANAGER'].includes(me.role);
  const [dates, setDates] = useState(NO_DATES);
  const VERIFY = ['VERIFY', 'Purchase Verification'], TO_RAISE = ['TO_RAISE', 'POs to Raise'], RAISED = ['RAISED', 'PO(s) Raised'];
  const tabOptions = me.role === 'ACCOUNTS'
    ? [['PENDING_ACCOUNTS', 'Pending Accounts'], ['ON_HOLD', 'On Hold']]
    : me.role === 'PURCHASE_MANAGER'
      ? [VERIFY, TO_RAISE, RAISED]
      : me.role === 'ADMIN'
        ? [['ALL', 'All Orders'], VERIFY, ['PENDING_ACCOUNTS', 'Accounts Review'], ['ON_HOLD', 'On Hold'], TO_RAISE, RAISED]
        : [['DRAFT', 'Drafts'], ['REJECTED', 'Rejected']];
  const [tab, setTab] = useState(me.role === 'ACCOUNTS' ? 'PENDING_ACCOUNTS' : me.role === 'PURCHASE_MANAGER' ? 'VERIFY' : me.role === 'ADMIN' ? 'ALL' : 'DRAFT');
  const displayRows = tab === 'ALL' ? rows : rows.filter((r) => bucket(r) === tab);

  const load = async (clear) => { const r = await api.get('orders/', { params: cleanParams(dates) }); setRows(r.data); if (clear === true) setSel(null); };
  useEffect(() => { load(); }, [dates]);
  useEffect(() => {
    if (['ADMIN', 'PURCHASE_MANAGER'].includes(me.role)) {
      api.get('distributors/').then((r) => setDistributors(r.data)); api.get('distributor-products/').then((r) => setDprods(r.data));
    }
    if (isSales) api.get('quotations/').then((r) => {
      setWon(r.data.filter((q) => q.status === 'WON'));
      const pre = params.get('quotation');
      if (pre) { const q = r.data.find((x) => String(x.id) === pre); setForm({ quotation: pre, customer_po_number: q?.po_number || '', customer_po_date: q?.po_date || today(), credit_days: 0, payment_terms: '', project: q?.latest?.subject || '' }); setParams({}); }
    });
  }, []);

  const create = async () => {
    setErr('');
    try { const r = await api.post('orders/', { ...form, customer_po_date: form.customer_po_date || null }); setForm(null); await load(); setSel(r.data.id); }
    catch (e) { setErr(errText(e)); }
  };
  const current = rows.find((r) => r.id === sel);

  return (
    <>
      <PageHeader title="Order Approval Forms" sub="Quotation → Sales OAF → Purchase verification → Accounts approval/hold → Purchase raises distributor PO(s)">
        {isSales && me.role !== 'ACCOUNTS' && <button onClick={() => setForm({ quotation: '', customer_po_number: '', customer_po_date: today(), credit_days: 0, payment_terms: '', project: '' })}>+ New Order Approval Form</button>}
      </PageHeader>
      {form && (
        <div className="card flat"><h3>New Order Approval Form (from a WON quotation)</h3>
          <div className="grid">
            <div><label>WON quotation *</label><select value={form.quotation} onChange={(e) => { const q = won.find((x) => String(x.id) === e.target.value); setForm({ ...form, quotation: e.target.value, project: q?.latest?.subject || form.project, customer_po_number: q?.po_number || form.customer_po_number }); }}>
              <option value="">-- select --</option>{won.map((q) => <option key={q.id} value={q.id}>{q.number} – {q.customer_name}</option>)}</select></div>
            <div><label>Customer PO number *</label><input value={form.customer_po_number} onChange={(e) => setForm({ ...form, customer_po_number: e.target.value })} /></div>
            <div><label>Customer PO date</label><input type="date" value={form.customer_po_date} onChange={(e) => setForm({ ...form, customer_po_date: e.target.value })} /></div>
            <div><label>Project / subject (used in documents)</label><input value={form.project} onChange={(e) => setForm({ ...form, project: e.target.value })} /></div>
            <div><label>Credit days</label><input type="number" value={form.credit_days} onChange={(e) => setForm({ ...form, credit_days: e.target.value })} /></div>
            <div><label>Payment terms</label><input value={form.payment_terms} onChange={(e) => setForm({ ...form, payment_terms: e.target.value })} /></div>
          </div>
          <p className="muted">Lines are copied from the latest revision of the quotation. Revise the quotation first if prices changed.</p>
          <p className="err">{err}</p><button onClick={create}>Create form</button> <button className="sec" onClick={() => setForm(null)}>Cancel</button>
        </div>)}
      <div className="btns" style={{ margin: '8px 0' }}>{tabOptions.map(([value, label]) => <button key={value} className={tab === value ? '' : 'sec'} onClick={() => { setTab(value); setSel(null); }}>{label}{value !== 'ALL' ? ` (${rows.filter((r) => bucket(r) === value).length})` : ` (${rows.length})`}</button>)}</div>
      <DateFilter value={dates} onChange={setDates} />
      <div className="card"><div className="tablewrap"><table>
        <thead><tr><th>No.</th><th>Form no.</th><th>Customer</th><th>Quotation</th><th>Customer PO</th><th className="num">Value (ex-GST)</th><th>Status</th><th /></tr></thead>
        <tbody>{displayRows.map((r, n) => <React.Fragment key={r.id}><tr><td>{n + 1}</td><td>{r.number}</td><td>{r.customer_name}</td><td>{r.quotation_number}</td><td>{r.customer_po_number}</td>
          <td className="num">{inr(r.subtotal)}</td><td><Badge v={r.status} label={r.status_label} /></td>
          <td><button className="sm" onClick={() => setSel(sel === r.id ? null : r.id)}>{sel === r.id ? 'Close' : 'Open'}</button></td></tr>
          {sel === r.id && <tr><td colSpan={8} style={{ padding: 0 }}><Detail key={r.id} o={r} me={me} reload={load} distributors={distributors} dprods={dprods} setTab={setTab} /></td></tr>}</React.Fragment>)}{displayRows.length === 0 && <tr><td colSpan={8} className="muted">No orders in this queue.</td></tr>}</tbody></table></div></div>
    </>
  );
}
