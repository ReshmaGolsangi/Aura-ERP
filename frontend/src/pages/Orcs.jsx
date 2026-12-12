// ORC (commission) module.
//  Accounts raises an ORC against ONE case, for selected product lines + quantities, as a % of AURA BL
//  (AURA BL per unit = net selling rate - purchase cost rate, ex-GST). Only the SUPER ADMIN approves / rejects.
//  TDS (10% above Rs 20,000 by default; configurable on the server) is frozen at approval.
//  Accounts then records payments of the NET amount until the balance is zero.
import React, { useEffect, useState } from 'react';
import api, { dmy, errText, inr, today } from '../api';
import { Badge, DateFilter, NO_DATES, PageHeader, cleanParams } from '../ui.jsx';

const MODES = ['NEFT/RTGS', 'UPI', 'CHEQUE', 'CASH', 'CARD'];

// ---- create / edit form ------------------------------------------------------------------
function OrcForm({ initial, onDone, onCancel }) {
  const [cases, setCases] = useState([]);
  const [recipients, setRecipients] = useState([]);
  const [f, setF] = useState(initial || { order: '', recipient: '', remarks: '' });
  const [caseInfo, setCaseInfo] = useState(null);
  const [sel, setSel] = useState({});               // order_item id -> { on, qty, pct }
  const [err, setErr] = useState('');
  const editing = Boolean(initial?.id);

  useEffect(() => {
    api.get('cases/').then((r) => setCases(r.data.rows));
    api.get('orc-recipients/', { params: { active: 1 } }).then((r) => setRecipients(r.data));
  }, []);
  useEffect(() => {
    if (!f.order) { setCaseInfo(null); return; }
    api.get(`cases/${f.order}/`).then((r) => {
      setCaseInfo(r.data);
      if (initial?.lines) setSel(Object.fromEntries(initial.lines.map((l) => [l.order_item, { on: true, qty: l.qty, pct: l.orc_percent }])));
    });
  }, [f.order]);

  const lines = caseInfo ? caseInfo.lines : [];
  // when editing, this ORC's own qty is not "used" yet
  const own = (id) => Number((initial?.lines || []).find((l) => l.order_item === id)?.qty || 0);
  const avail = (l) => Number(l.orc_available_qty) + own(l.id);
  const amountOf = (l) => { const s = sel[l.id]; return s?.on ? Number(s.qty || 0) * Number(l.bl_rate) * Number(s.pct || 0) / 100 : 0; };
  const gross = lines.reduce((a, l) => a + amountOf(l), 0);

  const save = async () => {
    setErr('');
    const body = { recipient: f.recipient, remarks: f.remarks,
      lines: lines.filter((l) => sel[l.id]?.on).map((l) => ({ order_item: l.id, qty: sel[l.id].qty, orc_percent: sel[l.id].pct })) };
    try {
      if (editing) await api.patch(`orcs/${initial.id}/edit/`, body);
      else await api.post('orcs/', { ...body, order: f.order });
      onDone();
    } catch (e) { setErr(errText(e)); }
  };

  return (
    <div className="card flat"><h3>{editing ? `Edit ${initial.number}` : 'New ORC'}</h3>
      <div className="grid">
        <div><label>Case (approved order) *</label><select disabled={editing} value={f.order} onChange={(e) => { setF({ ...f, order: e.target.value }); setSel({}); }}>
          <option value="">-- select --</option>{cases.map((c) => <option key={c.order} value={c.order}>{c.number} – {c.customer} {c.project ? `/ ${c.project}` : ''}</option>)}</select></div>
        <div><label>ORC recipient (master) *</label><select value={f.recipient} onChange={(e) => setF({ ...f, recipient: e.target.value })}>
          <option value="">-- select --</option>{recipients.map((r) => <option key={r.id} value={r.id}>{r.name} ({r.pan})</option>)}</select></div>
        <div><label>Remarks</label><input value={f.remarks} onChange={(e) => setF({ ...f, remarks: e.target.value })} /></div>
      </div>
      {caseInfo && <div className="tablewrap"><table style={{ marginTop: 10 }}>
        <thead><tr><th /><th>Product line</th><th className="num">Ordered</th><th className="num">Available for ORC</th><th className="num">AURA BL / unit</th><th className="num">ORC qty</th><th className="num">ORC % of BL</th><th className="num">ORC amount</th></tr></thead>
        <tbody>{lines.map((l) => { const s = sel[l.id] || {}; return (
          <tr key={l.id}><td><input type="checkbox" checked={Boolean(s.on)} disabled={avail(l) <= 0 || Number(l.bl_rate) <= 0}
            onChange={(e) => setSel({ ...sel, [l.id]: { on: e.target.checked, qty: s.qty || avail(l), pct: s.pct || '' } })} /></td>
          <td>{l.description}</td><td className="num">{Number(l.qty)}</td><td className="num">{avail(l)}</td><td className="num">{inr(l.bl_rate)}</td>
          <td style={{ width: 110 }}><input type="number" step="any" min="0" max={avail(l)} disabled={!s.on} value={s.qty ?? ''} onChange={(e) => setSel({ ...sel, [l.id]: { ...s, qty: e.target.value } })} /></td>
          <td style={{ width: 110 }}><input type="number" step="any" min="0" max="100" disabled={!s.on} value={s.pct ?? ''} onChange={(e) => setSel({ ...sel, [l.id]: { ...s, pct: e.target.value } })} /></td>
          <td className="num">{inr(amountOf(l))}</td></tr>); })}
          <tr className="tot"><td colSpan={7}>ORC gross (TDS is calculated when the Super Admin approves)</td><td className="num">{inr(gross)}</td></tr></tbody></table></div>}
      <p className="err">{err}</p>
      <button onClick={save}>{editing ? 'Save changes' : 'Save as draft'}</button> <button className="sec" onClick={onCancel}>Cancel</button>
    </div>
  );
}

// ---- detail panel ------------------------------------------------------------------------
function Detail({ o, me, reload, edit }) {
  const isAdmin = me.role === 'ADMIN';
  const [pay, setPay] = useState({ amount: o.balance, paid_on: today(), mode: 'NEFT/RTGS', reference: '', remarks: '' });
  const [err, setErr] = useState('');
  useEffect(() => { setPay({ amount: o.balance, paid_on: today(), mode: 'NEFT/RTGS', reference: '', remarks: '' }); setErr(''); }, [o.id, o.status, o.paid]);
  const act = async (path, body = {}) => { setErr(''); try { await api.post(`orcs/${o.id}/${path}/`, body); await reload(); } catch (e) { setErr(errText(e)); } };
  return (
    <div className="card flat">
      <h3>{o.number} · {o.recipient_name} ({o.recipient_pan}) <Badge v={o.status} label={o.status_label} /></h3>
      <p className="muted">Case {o.order_number} · {o.customer_name} · raised by {o.created_by_name} {dmy(o.created_at)}{o.approved_by_name ? ` · approved by ${o.approved_by_name} ${dmy(o.approved_at)}` : ''}{o.remarks ? ` · ${o.remarks}` : ''}</p>
      <p><b>OAF approved payment mode:</b> {o.approved_payment_mode || 'Not recorded'}</p>
      {o.status === 'REJECTED' && <p className="err">Rejected by Super Admin: {o.rejection_reason}</p>}
      <div className="tablewrap"><table><thead><tr><th>Product line</th><th className="num">Qty</th><th className="num">AURA BL / unit</th><th className="num">BL value</th><th className="num">ORC %</th><th className="num">ORC amount</th></tr></thead>
        <tbody>{o.lines.map((l) => <tr key={l.id}><td>{l.description}</td><td className="num">{Number(l.qty)}</td><td className="num">{inr(l.bl_rate)}</td><td className="num">{inr(l.bl_value)}</td><td className="num">{Number(l.orc_percent)}</td><td className="num">{inr(l.amount)}</td></tr>)}
          <tr className="tot"><td colSpan={5}>Gross ORC</td><td className="num">{inr(o.gross_amount)}</td></tr>
          <tr><td colSpan={5}>TDS {Number(o.tds_amount) > 0 ? `@ ${Number(o.tds_percent)}%` : '(not applicable)'}{o.status !== 'APPROVED' ? ' – estimate until approval' : ''}</td><td className="num">− {inr(o.tds_amount)}</td></tr>
          <tr className="tot"><td colSpan={5}>Net payable to recipient</td><td className="num">{inr(o.net_payable)}</td></tr></tbody></table></div>
      {o.status === 'APPROVED' && <>
        <p><b>Paid {inr(o.paid)}</b> · Balance <b className={Number(o.balance) > 0 ? 'err' : 'ok'}>{inr(o.balance)}</b></p>
        {o.payments.length > 0 && <div className="tablewrap"><table><thead><tr><th>Date</th><th className="num">Amount</th><th>Mode</th><th>UTR / Cheque</th><th>Remarks</th><th>By</th></tr></thead>
          <tbody>{o.payments.map((p) => <tr key={p.id}><td>{dmy(p.paid_on)}</td><td className="num">{inr(p.amount)}</td><td>{p.mode}</td><td>{p.reference}</td><td>{p.remarks}</td><td>{p.created_by_name}</td></tr>)}</tbody></table></div>}
        {Number(o.balance) > 0 && <div className="grid" style={{ marginTop: 10 }}>
          <div><label>Amount paid now (partial allowed)</label><input type="number" step="any" value={pay.amount} onChange={(e) => setPay({ ...pay, amount: e.target.value })} /></div>
          <div><label>Paid on</label><input type="date" value={pay.paid_on} onChange={(e) => setPay({ ...pay, paid_on: e.target.value })} /></div>
          <div><label>Mode</label><select value={pay.mode} onChange={(e) => setPay({ ...pay, mode: e.target.value })}>{MODES.map((m) => <option key={m}>{m}</option>)}</select></div>
          <div><label>UTR / Cheque no.</label><input value={pay.reference} onChange={(e) => setPay({ ...pay, reference: e.target.value })} /></div>
          <div><label>Remarks</label><input value={pay.remarks} onChange={(e) => setPay({ ...pay, remarks: e.target.value })} /></div></div>}
      </>}
      <p className="err">{err}</p>
      <div className="btns">
        {o.status === 'DRAFT' && <><button onClick={() => act('submit')}>Submit for Super Admin approval</button><button className="sec" onClick={edit}>Edit</button></>}
        {o.status === 'PENDING_APPROVAL' && isAdmin && <><button onClick={() => { if (window.confirm('Approve this ORC? Amounts and TDS will be frozen.')) act('approve'); }}>Approve (Super Admin)</button>
          <button className="del" onClick={() => { const reason = window.prompt('Reason for rejecting this ORC?'); if (reason) act('reject', { reason }); }}>Reject</button></>}
        {o.status === 'PENDING_APPROVAL' && !isAdmin && <span className="muted">Waiting for the Super Admin to approve.</span>}
        {o.status === 'REJECTED' && <button onClick={() => act('reopen')}>Re-open as draft</button>}
        {o.status === 'APPROVED' && Number(o.balance) > 0 && <button onClick={() => act('pay', pay)}>Record payment</button>}
        {(['DRAFT', 'PENDING_APPROVAL', 'REJECTED'].includes(o.status) || (o.status === 'APPROVED' && isAdmin && o.payments.length === 0)) &&
          <button className="del" onClick={() => { if (window.confirm(`Cancel ${o.number}?`)) act('cancel'); }}>Cancel ORC</button>}
      </div>
    </div>
  );
}

export default function Orcs({ me }) {
  const [rows, setRows] = useState([]);
  const [sel, setSel] = useState(null);
  const [form, setForm] = useState(null);
  const [status, setStatus] = useState('');
  const [dates, setDates] = useState(NO_DATES);
  const [err, setErr] = useState('');
  const load = async () => {
    try { const r = await api.get('orcs/', { params: { ...cleanParams(dates), ...(status ? { status } : {}) } }); setRows(r.data); setErr(''); }
    catch (e) { setErr(errText(e)); }
  };
  useEffect(() => { load(); }, [dates, status]);
  const current = rows.find((r) => r.id === sel);
  return (
    <>
      <PageHeader title="ORC – Commission" sub="Raise ORC on a case → Super Admin approves (TDS applied) → Accounts pays → case closes when everything is settled">
        <button onClick={() => { setSel(null); setForm({}); }}>+ New ORC</button></PageHeader>
      {form && <OrcForm initial={form.id ? form : null} onDone={() => { setForm(null); load(); }} onCancel={() => setForm(null)} />}
      <div className="row" style={{ alignItems: 'flex-end' }}>
        <div><label>Status</label><select value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All</option>
          {[['DRAFT', 'Draft'], ['PENDING_APPROVAL', 'Awaiting Super Admin'], ['APPROVED', 'Approved'], ['REJECTED', 'Rejected'], ['CANCELLED', 'Cancelled']].map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
      </div>
      <DateFilter value={dates} onChange={setDates} />
      <p className="err">{err}</p>
      <div className="card"><div className="tablewrap"><table>
        <thead><tr><th>ORC no.</th><th>Case</th><th>Customer</th><th>Recipient (PAN)</th><th>OAF payment mode</th><th className="num">Gross</th><th className="num">TDS</th><th className="num">Net</th><th className="num">Paid</th><th className="num">Balance</th><th>Status</th><th /></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.id}><td>{r.number}</td><td>{r.order_number}</td><td>{r.customer_name}</td><td>{r.recipient_name} ({r.recipient_pan})</td><td>{r.approved_payment_mode || "?"}</td>
          <td className="num">{inr(r.gross_amount)}</td><td className="num">{inr(r.tds_amount)}</td><td className="num">{inr(r.net_payable)}</td><td className="num">{inr(r.paid)}</td>
          <td className="num">{inr(r.balance)}</td><td><Badge v={r.status} label={r.status_label} /></td><td><button className="sm" onClick={() => { setForm(null); setSel(r.id); }}>Open</button></td></tr>)}
          {rows.length === 0 && <tr><td colSpan={12} className="muted">No ORCs found.</td></tr>}</tbody></table></div></div>
      {current && <Detail key={current.id} o={current} me={me} reload={load} edit={() => setForm({ ...current })} />}
    </>
  );
}
