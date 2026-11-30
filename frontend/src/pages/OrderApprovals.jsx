// OAF queue: Sales submits -> Accounts approves/holds/rejects -> Purchase selects distributors/cost and raises auto-filled POs.
// Stock increases on distributor invoice receipt and decreases on customer tax invoice issuance.
import React, { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import api, { dmy, errText, inr, today } from '../api';
import { Badge, PageHeader } from '../ui.jsx';

const FLOW = [['DRAFT', 'Sales prepares'], ['PENDING_ACCOUNTS', 'Accounts review'], ['PENDING_PURCHASE', 'Purchase places order'], ['PURCHASE_ORDER_RAISED', 'Distributor PO raised']];
const SALES = ['SALES', 'SALES_MANAGER'];

function Steps({ status }) {
  const idx = status === 'APPROVED' ? FLOW.length : (status === 'ON_HOLD' ? FLOW.findIndex(([k]) => k === 'PENDING_ACCOUNTS') : FLOW.findIndex(([k]) => k === status));
  const bad = ['REJECTED', 'STOPPED'].includes(status);
  return (
    <div className="steps">
      {FLOW.map(([k, l], i) => <span key={k} className={`step ${!bad && i < idx ? 'done' : ''} ${!bad && i === idx ? (status === 'APPROVED' || status === 'PURCHASE_ORDER_RAISED' ? 'done' : 'now') : ''}`}>{i + 1}. {l}</span>)}
      {status === 'ON_HOLD' && <span className="step bad">On hold by Accounts</span>}
      {bad && <span className="step bad">{status === 'REJECTED' ? 'Rejected' : 'Stopped by Super Admin'}</span>}
    </div>
  );
}

function Detail({ o, me, reload, distributors, dprods, setTab }) {
  const isAdmin = me.role === 'ADMIN';
  const can = (...r) => isAdmin || r.includes(me.role);
  const [lines, setLines] = useState(o.items.map((i) => ({ id: i.id, distributor: i.distributor || '', cost_rate: i.cost_rate })));
  const [remarks, setRemarks] = useState('');
  const [credit, setCredit] = useState(o.credit_days);
  const [terms, setTerms] = useState(o.payment_terms || '');
  const [holdUntil, setHoldUntil] = useState(o.accounts_hold_until || today());
  const [holdReason, setHoldReason] = useState('');
  const [err, setErr] = useState('');
  useEffect(() => { setLines(o.items.map((i) => ({ id: i.id, distributor: i.distributor || '', cost_rate: i.cost_rate }))); setCredit(o.credit_days); setTerms(o.payment_terms || ''); setHoldUntil(o.accounts_hold_until || today()); setHoldReason(o.accounts_hold_reason || ''); setErr(''); }, [o.id, o.status]);

  const act = async (path, body = {}) => {
    setErr('');
    try {
      await api.post(`orders/${o.id}/${path}/`, body);
      // Keep department queues aligned with the workflow transition.
      const nextTab = { accounts_approve: me.role === 'ACCOUNTS' ? 'PENDING_ACCOUNTS' : 'PENDING_PURCHASE', accounts_hold: 'ON_HOLD', accounts_resume_hold: 'PENDING_ACCOUNTS', purchase_verify: 'PURCHASE_ORDER_RAISED' }[path] || (path === 'submit' && me.role === 'ADMIN' ? 'PENDING_ACCOUNTS' : undefined);
      if (nextTab) setTab(nextTab);
      if (path === 'submit') window.alert('Order Approval submitted to Accounts. It is removed from the Sales queue.');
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
  const accountsReview = o.status === 'PENDING_ACCOUNTS' && can('ACCOUNTS');
  const accountsHold = o.status === 'ON_HOLD' && can('ACCOUNTS');
  const cost = (it) => Number(it.cost_rate) * Number(it.qty);
  const marginTotal = o.items.reduce((a, i) => a + Number(i.taxable) - cost(i), 0);

  return (
    <div className="card flat">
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
          {can('PURCHASE_MANAGER', 'ACCOUNTS') && <th className="num">Margin</th>}<th className="num">Received</th><th className="num">Invoiced</th></tr></thead>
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
              <td className="num">{it.is_stock_item ? Number(it.received_qty) : '–'}</td><td className="num">{Number(it.invoiced_qty)}</td>
            </tr>);
        })}
          <tr className="tot"><td colSpan={4}>Total</td><td className="num">{inr(o.subtotal)}</td><td colSpan={can('PURCHASE_MANAGER', 'ACCOUNTS') ? 2 : 1} />{can('PURCHASE_MANAGER', 'ACCOUNTS') && <td className="num">{inr(marginTotal)}</td>}<td colSpan={2} className="muted">GST {inr(o.tax_total)} · Grand total {inr(o.grand_total)}</td></tr>
        </tbody></table></div>

      {o.purchase_orders.length > 0 && <p style={{ marginTop: 10 }}>Distributor PO(s) raised from this OAF: {o.purchase_orders.map((p) => <span key={p.id} style={{ marginRight: 8 }}><b>{p.number}</b> ({p.distributor}) <Badge v={p.status} /></span>)}</p>}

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
        {o.status === 'DRAFT' && can(...SALES) && <><button onClick={() => act('submit')}>Submit to Accounts for approval</button>
          <button className="del" onClick={async () => { if (window.confirm('Delete this draft?')) { await api.delete(`orders/${o.id}/`); reload(true); } }}>Delete draft</button></>}
        {editingPurchase && <><button onClick={() => act('purchase_verify', { items: lines, remarks })}>Raise Distributor PO(s)</button>
          <button className="del" onClick={() => ask('Reason for rejecting?', 'reject')}>Reject</button></>}
        {accountsReview && <><button onClick={() => act('accounts_approve', { credit_days: credit, payment_terms: terms, remarks })}>Approve &amp; send to Purchase</button>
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
  const tabOptions = me.role === 'ACCOUNTS'
    ? [['PENDING_ACCOUNTS', 'Pending Accounts'], ['ON_HOLD', 'On Hold']]
    : me.role === 'PURCHASE_MANAGER'
      ? [['PENDING_PURCHASE', 'Orders to Place'], ['PURCHASE_ORDER_RAISED', 'PO Raised']]
      : me.role === 'ADMIN'
        ? [['ALL', 'All Orders'], ['PENDING_ACCOUNTS', 'Accounts Review'], ['ON_HOLD', 'On Hold'], ['PENDING_PURCHASE', 'Orders to Place'], ['PURCHASE_ORDER_RAISED', 'PO Raised']]
        : [['DRAFT', 'Drafts'], ['REJECTED', 'Rejected']];
  const [tab, setTab] = useState(me.role === 'ACCOUNTS' ? 'PENDING_ACCOUNTS' : me.role === 'PURCHASE_MANAGER' ? 'PENDING_PURCHASE' : me.role === 'ADMIN' ? 'ALL' : 'DRAFT');
  const displayRows = tab === 'ALL' ? rows : rows.filter((r) => r.status === tab);

  const load = async (clear) => { const r = await api.get('orders/'); setRows(r.data); if (clear === true) setSel(null); };
  useEffect(() => {
    load();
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
      <PageHeader title="Order Approval Forms" sub="Quotation → Sales OAF → Accounts approval/hold → Purchase raises distributor PO">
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
      <div className="btns" style={{ margin: '8px 0' }}>{tabOptions.map(([value, label]) => <button key={value} className={tab === value ? '' : 'sec'} onClick={() => { setTab(value); setSel(null); }}>{label}{value !== 'ALL' ? ` (${rows.filter((r) => r.status === value).length})` : ` (${rows.length})`}</button>)}</div>
      <div className="card"><div className="tablewrap"><table>
        <thead><tr><th>Form no.</th><th>Customer</th><th>Quotation</th><th>Customer PO</th><th className="num">Value (ex-GST)</th><th>Status</th><th /></tr></thead>
        <tbody>{displayRows.map((r) => <tr key={r.id}><td>{r.number}</td><td>{r.customer_name}</td><td>{r.quotation_number}</td><td>{r.customer_po_number}</td>
          <td className="num">{inr(r.subtotal)}</td><td><Badge v={r.status} label={r.status_label} /></td>
          <td><button className="sm" onClick={() => setSel(r.id)}>Open</button></td></tr>)}{displayRows.length === 0 && <tr><td colSpan={7} className="muted">No orders in this queue.</td></tr>}</tbody></table></div></div>
      {current && <Detail key={current.id} o={current} me={me} reload={load} distributors={distributors} dprods={dprods} setTab={setTab} />}
    </>
  );
}
