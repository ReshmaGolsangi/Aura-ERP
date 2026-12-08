// Accounts invoice queue in three collapsible sections:
//   Pending   - goods received and not yet billed  -> Accounts creates the Customer Tax Invoice here
//   Waiting   - approved, but the distributor goods have not arrived yet (nothing to bill)
//   Completed - every line fully invoiced
// All three honour the date / month / year filter. Credit terms: single due date or custom instalments.
import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import api, { dmy, errText, inr, sendDoc, today } from '../api';
import { Badge, Collapsible, DateFilter, Empty, NO_DATES, PageHeader, cleanParams } from '../ui.jsx';

export default function PendingInvoices() {
  const go = useNavigate();
  const [q, setQ] = useState({ pending: [], waiting: [], completed: [], counts: { pending: 0, waiting: 0, completed: 0 } });
  const [dates, setDates] = useState(NO_DATES);
  const [form, setForm] = useState(null);
  const [err, setErr] = useState('');
  const [loading, setLoading] = useState(true);
  // Keep the queue load state visible; an authorization/network failure must not
  // silently look like an empty billing queue.
  const load = async () => {
    setLoading(true); setErr('');
    try { const r = await api.get('invoice-queue/', { params: cleanParams(dates) }); setQ(r.data); }
    catch (e) { setErr(errText(e)); }
    finally { setLoading(false); }
  };
  useEffect(() => { load(); }, [dates]);

  const open = (o) => setForm({
    order: o.id, ref: o, number: o.number, customer: o.customer_name, invoice_date: today(), credit_days: o.credit_days, terms: o.payment_terms || '', split: false, installments: [],
    lines: o.items.filter((i) => Number(i.invoiceable_qty) > 0).map((i) => ({ order_item: i.id, description: i.description, max: Number(i.invoiceable_qty), qty: Number(i.invoiceable_qty), rate: Number(i.rate), disc: Number(i.discount_percent), gst: Number(i.gst_percent) })),
  });
  const setLine = (i, patch) => setForm({ ...form, lines: form.lines.map((l, k) => (k === i ? { ...l, ...patch } : l)) });
  const total = form ? form.lines.reduce((a, l) => { const t = l.qty * l.rate * (1 - l.disc / 100); return a + t + (t * l.gst) / 100; }, 0) : 0;
  const dueDefault = () => { const d = new Date(form.invoice_date); d.setDate(d.getDate() + Number(form.credit_days || 0)); return d.toISOString().slice(0, 10); };
  const startSplit = () => setForm({ ...form, split: true, installments: [{ label: 'Instalment 1', due_date: dueDefault(), amount: (total / 2).toFixed(2) }, { label: 'Instalment 2', due_date: dueDefault(), amount: (total - Number((total / 2).toFixed(2))).toFixed(2) }] });
  const setInst = (i, patch) => setForm({ ...form, installments: form.installments.map((x, k) => (k === i ? { ...x, ...patch } : x)) });
  const instSum = form ? form.installments.reduce((a, x) => a + Number(x.amount || 0), 0) : 0;

  const save = async () => {
    setErr('');
    try {
      const r = await api.post('tax-invoices/', { order: form.order, invoice_date: form.invoice_date, credit_days: form.credit_days, terms: form.terms,
        installments: form.split ? form.installments : [], items: form.lines.filter((l) => Number(l.qty) > 0).map((l) => ({ order_item: l.order_item, qty: l.qty })) });
      setForm(null); load();
      if (window.confirm(`Tax invoice ${r.data.number} created and stock deducted. Send it to the customer now (email + WhatsApp)?`)) sendDoc(`tax-invoices/${r.data.id}/`);
      go('/tax-invoices');
    } catch (e) { setErr(errText(e)); }
  };

  return (
    <>
      <PageHeader title="Customer Tax Invoices – Pending / Completed" sub="Pending = received goods not yet billed. Completed = every line fully invoiced."><button className="sec" onClick={load}>Refresh queue</button></PageHeader>
      <DateFilter value={dates} onChange={setDates} />
      {form && (
        <div className="card flat"><h3>Generate Tax Invoice – {form.number} · {form.customer}</h3>
          <p className="muted" style={{ marginTop: 0 }}><b>OAF:</b> {form.ref.number} · <b>Quotation:</b> {form.ref.quotation_number} (Rev {form.ref.revision_no}) · <b>Customer PO:</b> {form.ref.customer_po_number}{form.ref.customer_po_date ? ` dated ${dmy(form.ref.customer_po_date)}` : ''}<br /><b>Distributor PO(s):</b> {(form.ref.purchase_orders || []).map((p) => `${p.number} (${p.distributor}${(p.invoices || []).length ? '; inv ' + p.invoices.map((i) => i.invoice_no).join(', ') : ''})`).join('; ') || '–'}</p>
          <div className="grid">
            <div><label>Invoice date</label><input type="date" value={form.invoice_date} onChange={(e) => setForm({ ...form, invoice_date: e.target.value })} /></div>
            <div><label>Credit days</label><input type="number" value={form.credit_days} onChange={(e) => setForm({ ...form, credit_days: e.target.value })} /></div>
            <div><label>Due date (if single payment)</label><input readOnly value={dmy(dueDefault())} /></div>
            <div><label>Payment terms</label><input value={form.terms} onChange={(e) => setForm({ ...form, terms: e.target.value })} /></div>
          </div>
          <div className="tablewrap"><table style={{ marginTop: 10 }}><thead><tr><th>Item</th><th className="num">Available to invoice</th><th className="num">Invoice qty</th><th className="num">Rate</th><th className="num">Amount incl. GST</th></tr></thead>
            <tbody>{form.lines.map((l, i) => { const t = l.qty * l.rate * (1 - l.disc / 100); return <tr key={l.order_item}><td>{l.description}</td><td className="num">{l.max}</td>
              <td style={{ width: 130 }}><input type="number" step="any" min="0" max={l.max} value={l.qty} onChange={(e) => setLine(i, { qty: e.target.value })} /></td>
              <td className="num">{inr(l.rate)}</td><td className="num">{inr(t + (t * l.gst) / 100)}</td></tr>; })}
              <tr className="tot"><td colSpan={4}>Invoice total</td><td className="num">{inr(total)}</td></tr></tbody></table></div>
          <div style={{ marginTop: 10 }}>
            {!form.split ? <button className="sec sm" onClick={startSplit}>Split payment into instalments…</button> : <>
              <h3>Instalment schedule (reminders follow these dates)</h3>
              {form.installments.map((x, i) => <div className="row" key={i} style={{ marginBottom: 6 }}>
                <div><label>Label</label><input value={x.label} onChange={(e) => setInst(i, { label: e.target.value })} /></div>
                <div><label>Due date</label><input type="date" value={x.due_date} onChange={(e) => setInst(i, { due_date: e.target.value })} /></div>
                <div><label>Amount</label><input type="number" step="any" value={x.amount} onChange={(e) => setInst(i, { amount: e.target.value })} /></div>
                <button className="sm del" onClick={() => setForm({ ...form, installments: form.installments.filter((_, k) => k !== i) })}>✕</button></div>)}
              <button className="sm sec" onClick={() => setForm({ ...form, installments: [...form.installments, { label: `Instalment ${form.installments.length + 1}`, due_date: dueDefault(), amount: '0' }] })}>+ Add instalment</button>{' '}
              <button className="sm sec" onClick={() => setForm({ ...form, split: false, installments: [] })}>Use single payment</button>
              <p className={Math.abs(instSum - total) < 0.02 ? 'ok' : 'err'}>Instalments total {inr(instSum)} / invoice total {inr(total)}</p></>}
          </div>
          <p className="err">{err}</p><button onClick={save}>Generate tax invoice &amp; deduct stock</button> <button className="sec" onClick={() => setForm(null)}>Cancel</button>
        </div>)}
      {err && <div className="card"><p className="err">Unable to load the Accounts invoice queue: {err}</p><button onClick={load}>Retry</button></div>}
      {loading && <p className="muted">Loading invoice queue…</p>}
      <Collapsible title="Pending – ready to invoice" count={q.counts.pending} tone="blue" defaultOpen>
        {q.pending.length === 0 ? <Empty>Nothing pending. Orders appear here after the distributor invoice is recorded and goods are received.</Empty> :
          <div className="tablewrap"><table><thead><tr><th>OAF</th><th>Quotation / Rev</th><th>Customer</th><th>Customer PO</th><th>Distributor PO / invoice</th><th>Ready to invoice</th><th>Credit days</th><th /></tr></thead>
            <tbody>{q.pending.map((o) => <tr key={o.id}><td>{o.number}</td><td>{o.quotation_number} / Rev {o.revision_no}</td><td>{o.customer_name}</td><td>{o.customer_po_number}</td>
              <td>{(o.purchase_orders || []).map((p) => `${p.number}${(p.invoices || []).length ? ' / ' + p.invoices.map((i) => i.invoice_no).join(', ') : ''}`).join('; ')}</td>
              <td>{o.items.filter((i) => Number(i.invoiceable_qty) > 0).map((i) => `${i.description} × ${Number(i.invoiceable_qty)}`).join('; ')}</td>
              <td>{o.credit_days}</td><td><button className="sm" onClick={() => open(o)}>Create tax invoice</button></td></tr>)}</tbody></table></div>}
      </Collapsible>
      <Collapsible title="Waiting for goods from the distributor" count={q.counts.waiting} tone="amber">
        {q.waiting.length === 0 ? <Empty>No approved order is waiting for goods.</Empty> :
          <div className="tablewrap"><table><thead><tr><th>Order</th><th>Customer</th><th>Approved on</th><th>Still to receive / invoice</th></tr></thead>
            <tbody>{q.waiting.map((o) => <tr key={o.id}><td>{o.number}</td><td>{o.customer_name}</td><td>{dmy(o.created_at)}</td>
              <td>{o.items.filter((i) => Number(i.invoiced_qty) < Number(i.qty)).map((i) => `${i.description}: ordered ${Number(i.qty)}, received ${Number(i.received_qty)}, invoiced ${Number(i.invoiced_qty)}`).join('; ')}</td></tr>)}</tbody></table></div>}
      </Collapsible>
      <Collapsible title="Completed – fully invoiced" count={q.counts.completed} tone="green">
        {q.completed.length === 0 ? <Empty>No completed orders in this period.</Empty> :
          <div className="tablewrap"><table><thead><tr><th>Order</th><th>Customer</th><th>Customer PO</th><th>Project</th><th>Last invoice</th><th className="num">Order value (ex-GST)</th></tr></thead>
            <tbody>{q.completed.map((o) => <tr key={o.id}><td>{o.number}</td><td>{o.customer_name}</td><td>{o.customer_po_number}</td><td>{o.project}</td><td>{dmy(o.last_invoice_date)}</td><td className="num">{inr(o.subtotal)}</td></tr>)}</tbody></table></div>}
      </Collapsible>
    </>
  );
}
