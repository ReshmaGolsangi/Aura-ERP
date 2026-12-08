// Distributor invoice receipt: pick the PO, enter what actually arrived. Saving INCREASES stock.
import React, { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import api, { dmy, errText, inr, today } from '../api';
import { PageHeader } from '../ui.jsx';

export default function DistributorInvoices({ me }) {
  const [params, setParams] = useSearchParams();
  const canEdit = ['ADMIN', 'PURCHASE_MANAGER'].includes(me.role);
  const [rows, setRows] = useState([]);
  const [pos, setPos] = useState([]);
  const [selectedPoId, setSelectedPoId] = useState('');   // keeps the dropdown on the chosen PO
  const [form, setForm] = useState(null);
  const [err, setErr] = useState('');

  const load = () => api.get('distributor-invoices/').then((r) => setRows(r.data));
  const loadPos = () => api.get('purchase-orders/').then((r) => { setPos(r.data); return r.data; });
  const selectedPo = pos.find((p) => String(p.id) === String(selectedPoId));

  const open = (po) => {
    setErr('');
    setSelectedPoId(String(po.id));
    setForm({
      po: po.id, invoice_no: '', invoice_date: today(), received_on: today(), notes: '',
      lines: po.items.map((i) => ({ po_item: i.id, description: i.description, pending: Number(i.qty) - Number(i.received_qty), qty: Number(i.qty) - Number(i.received_qty), rate: i.rate })),
    });
  };
  const choose = (id) => {
    if (!id) { setSelectedPoId(''); setForm(null); return; }
    const po = pos.find((p) => String(p.id) === String(id));
    if (po) open(po);
  };
  const cancel = () => { setForm(null); setSelectedPoId(''); };

  useEffect(() => {
    load();
    loadPos().then((list) => {
      const id = params.get('po');
      if (id && canEdit) { const po = list.find((p) => String(p.id) === id); if (po) open(po); setParams({}); }
    });
  }, []);

  const save = async () => {
    setErr('');
    if (!form.po) { setErr('Select a purchase order first.'); return; }
    try {
      await api.post('distributor-invoices/', { po: form.po, invoice_no: form.invoice_no, invoice_date: form.invoice_date, received_on: form.received_on, notes: form.notes,
        items: form.lines.filter((l) => Number(l.qty) > 0).map((l) => ({ po_item: l.po_item, qty: l.qty, rate: l.rate })) });
      cancel(); load(); loadPos();
      alert('Distributor invoice recorded. Stock has been increased.');
    } catch (e) { setErr(errText(e)); }
  };
  const setLine = (i, patch) => setForm({ ...form, lines: form.lines.map((l, k) => (k === i ? { ...l, ...patch } : l)) });
  const receivable = pos.filter((p) => !['RECEIVED', 'CANCELLED'].includes(p.status));
  const pendingOf = (p) => p.items.reduce((a, i) => a + Number(i.qty) - Number(i.received_qty), 0);

  return (
    <>
      <PageHeader title="Distributor Invoices" sub="Record the invoice received from the distributor – stock goes UP only here.">
        {canEdit && <div style={{ width: 340 }}><label>Receive against PO</label>
          <select value={selectedPoId} onChange={(e) => choose(e.target.value)}>
            <option value="">-- select PO --</option>
            {receivable.filter((p) => pendingOf(p) > 0).map((p) => <option key={p.id} value={String(p.id)}>{p.number} – {p.distributor_name}{p.order_number ? ` – ${p.order_number}` : ''}</option>)}
          </select></div>}
      </PageHeader>
      {form && selectedPo && (
        <div className="card flat"><h3>Record distributor invoice – {selectedPo.number}</h3>
          <p className="muted" style={{ marginTop: 0 }}>
            <b>Distributor:</b> {selectedPo.distributor_name}
            {selectedPo.order_number ? <> · <b>OAF:</b> {selectedPo.order_number} · <b>Quotation:</b> {selectedPo.quotation_number} (Rev {selectedPo.revision_no}) · <b>Customer PO:</b> {selectedPo.customer_po_number || '–'}</> : <> · <i>Legacy PO – not linked to an OAF</i></>}
            {' '}· <b>End user:</b> {selectedPo.end_user || '–'}{selectedPo.end_user_email ? ` (${selectedPo.end_user_email})` : ''}
          </p>
          <div className="grid">
            <div><label>Distributor invoice no. *</label><input value={form.invoice_no} onChange={(e) => setForm({ ...form, invoice_no: e.target.value })} /></div>
            <div><label>Invoice date</label><input type="date" value={form.invoice_date} onChange={(e) => setForm({ ...form, invoice_date: e.target.value })} /></div>
            <div><label>Goods received on</label><input type="date" value={form.received_on} onChange={(e) => setForm({ ...form, received_on: e.target.value })} /></div>
            <div><label>Notes</label><input value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></div>
          </div>
          <div className="tablewrap"><table style={{ marginTop: 10 }}><thead><tr><th>Item</th><th className="num">Ordered on PO</th><th className="num">Pending on PO</th><th className="num">Received now</th><th className="num">Rate (distributor invoice, ex-GST)</th></tr></thead>
            <tbody>{form.lines.map((l, i) => { const it = selectedPo.items.find((x) => x.id === l.po_item); return <tr key={l.po_item}><td>{l.description}</td><td className="num">{it ? Number(it.qty) : ''}</td><td className="num">{l.pending}</td>
              <td style={{ width: 130 }}><input type="number" step="any" min="0" max={l.pending} value={l.qty} onChange={(e) => setLine(i, { qty: e.target.value })} /></td>
              <td style={{ width: 150 }}><input type="number" step="any" value={l.rate} onChange={(e) => setLine(i, { rate: e.target.value })} /></td></tr>; })}</tbody></table></div>
          <p className="err">{err}</p><button onClick={save}>Save &amp; update stock</button> <button className="sec" onClick={cancel}>Cancel</button>
        </div>)}
      <div className="card"><div className="tablewrap"><table>
        <thead><tr><th>Recorded</th><th>Distributor</th><th>Invoice no.</th><th>PO</th><th>OAF</th><th>Invoice date</th><th className="num">Taxable</th><th className="num">GST</th><th className="num">Total</th><th>Lines</th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.id}><td>{dmy(r.received_on)}</td><td>{r.distributor_name}</td><td>{r.invoice_no}</td><td>{r.po_number}</td><td>{r.order_number || '–'}</td><td>{dmy(r.invoice_date)}</td>
          <td className="num">{inr(r.subtotal)}</td><td className="num">{inr(r.tax_total)}</td><td className="num">{inr(r.grand_total)}</td>
          <td>{r.items.map((i) => `${i.description} × ${Number(i.qty)}`).join('; ')}</td></tr>)}</tbody></table></div></div>
    </>
  );
}
