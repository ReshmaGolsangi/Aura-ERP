// Purchase orders to distributors. Only products the distributor supplies can be picked (cost price auto-filled).
import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import api, { dmy, errText, inr, openPdf, sendDoc } from '../api';
import { Badge, PageHeader } from '../ui.jsx';

// PARTIAL / RECEIVED are set automatically when a distributor invoice is received (keeps stock correct).
const STATUS = ['DRAFT', 'SENT', 'CONFIRMED', 'CANCELLED'];
const blankItem = { product: '', description: '', hsn_sac: '', qty: 1, rate: 0, gst_percent: 18 };

export default function PurchaseOrders({ me }) {
  const go = useNavigate();
  const canEdit = ['ADMIN', 'PURCHASE_MANAGER'].includes(me.role);
  const [rows, setRows] = useState([]);
  const [dists, setDists] = useState([]);
  const [dprods, setDprods] = useState([]);
  const [form, setForm] = useState(null);
  const [err, setErr] = useState('');

  const load = () => api.get('purchase-orders/').then((r) => setRows(r.data));
  useEffect(() => { load(); api.get('distributors/').then((r) => setDists(r.data)); }, []);
  const loadProducts = (d) => (d ? api.get('distributor-products/', { params: { distributor: d } }).then((r) => setDprods(r.data)) : setDprods([]));

  const chooseDist = (d) => { setForm({ ...form, distributor: d, items: [{ ...blankItem }] }); loadProducts(d); };
  const edit = (po) => { loadProducts(po.distributor); setForm({ id: po.id, distributor: po.distributor, expected_delivery: po.expected_delivery || '', reference: po.reference, end_user: po.end_user, project: po.project, notes: po.notes, terms: po.terms, locked: po.items.some((i) => Number(i.received_qty) > 0), items: po.items.map(({ taxable, tax, id, received_qty, ...i }) => i) }); };
  const setItem = (idx, patch) => setForm({ ...form, items: form.items.map((it, i) => (i === idx ? { ...it, ...patch } : it)) });
  const pick = (idx, pid) => {
    const d = dprods.find((x) => String(x.product) === pid);
    setItem(idx, d ? { product: d.product, description: d.product_name, hsn_sac: d.product_hsn, rate: d.cost_price, gst_percent: d.product_gst } : { product: '' });
  };
  const sub = form ? form.items.reduce((a, i) => a + i.qty * i.rate, 0) : 0;
  const tax = form ? form.items.reduce((a, i) => a + (i.qty * i.rate * i.gst_percent) / 100, 0) : 0;

  const save = async () => {
    setErr('');
    const { locked, ...rest } = form;
    const body = { ...rest, expected_delivery: form.expected_delivery || null, items: form.items.map((i) => ({ ...i, product: i.product || null })) };
    try { form.id ? await api.patch(`purchase-orders/${form.id}/`, body) : await api.post('purchase-orders/', body); setForm(null); load(); }
    catch (e) { setErr(errText(e)); }
  };

  return (
    <>
      <PageHeader title="Purchase Orders" sub="POs created from approved orders are auto-filled; you can also raise manual POs.">
        {canEdit && <button onClick={() => { setDprods([]); setForm({ distributor: '', expected_delivery: '', reference: '', end_user: '', project: '', notes: '', terms: '', items: [] }); }}>+ New PO</button>}</PageHeader>
      <div className="card">
      {form && (
        <div className="card" style={{ background: '#f8fafc', marginTop: 12 }}>
          <div className="grid">
            <div><label>Distributor *</label><select value={form.distributor} disabled={!!form.id} onChange={(e) => chooseDist(e.target.value)}>
              <option value="">-- select --</option>{dists.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}</select></div>
            <div><label>Expected delivery</label><input type="date" value={form.expected_delivery} onChange={(e) => setForm({ ...form, expected_delivery: e.target.value })} /></div>
            <div><label>Reference (customer / quotation)</label><input value={form.reference} onChange={(e) => setForm({ ...form, reference: e.target.value })} /></div>
            <div><label>End-user company</label><input value={form.end_user} onChange={(e) => setForm({ ...form, end_user: e.target.value })} /></div>
            <div><label>Project / subject</label><input value={form.project} onChange={(e) => setForm({ ...form, project: e.target.value })} /></div>
          </div>
          {form.locked && <p className="err">Goods already received against this PO: lines are locked (header, notes and terms can still be edited).</p>}
          {form.distributor && <>
            <table style={{ marginTop: 10 }}><thead><tr><th>Product</th><th>Description</th><th>Qty</th><th>Cost rate</th><th>GST %</th><th>Amount</th><th /></tr></thead>
              <tbody>{form.items.map((it, idx) => (
                <tr key={idx}>
                  <td style={{ width: 170 }}><select value={it.product || ''} onChange={(e) => pick(idx, e.target.value)}><option value="">-- pick --</option>{dprods.map((d) => <option key={d.id} value={d.product}>{d.product_code}</option>)}</select></td>
                  <td><input value={it.description} onChange={(e) => setItem(idx, { description: e.target.value })} /></td>
                  {['qty', 'rate', 'gst_percent'].map((k) => <td key={k} style={{ width: 100 }}><input type="number" step="any" value={it[k]} onChange={(e) => setItem(idx, { [k]: Number(e.target.value) })} /></td>)}
                  <td>{inr(it.qty * it.rate)}</td>
                  <td><button className="sm del" onClick={() => setForm({ ...form, items: form.items.filter((_, i) => i !== idx) })}>✕</button></td></tr>))}</tbody></table>
            <button className="sec sm" onClick={() => setForm({ ...form, items: [...form.items, { ...blankItem }] })}>+ Add line</button>
            <p><b>Subtotal {inr(sub)} · GST {inr(tax)} · Total {inr(sub + tax)}</b></p></>}
          <div className="grid"><div><label>Terms (blank = default)</label><textarea rows={2} value={form.terms} onChange={(e) => setForm({ ...form, terms: e.target.value })} /></div>
            <div><label>Notes</label><textarea rows={2} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></div></div>
          <p className="err">{err}</p><button onClick={save}>{form.id ? 'Save changes' : 'Create PO'}</button> <button className="sec" onClick={() => setForm(null)}>Cancel</button>
        </div>)}
      <div className="tablewrap"><table style={{ marginTop: 12 }}><thead><tr><th>PO No</th><th>Distributor</th><th>End user</th><th>Order</th><th>Date</th><th>Total</th><th>Status</th><th /></tr></thead>
        <tbody>{rows.map((po) => (
          <tr key={po.id}><td>{po.number}</td><td>{po.distributor_name}</td><td>{po.end_user}</td><td>{po.order_number}</td><td>{dmy(po.order_date)}</td><td>{inr(po.grand_total)}</td>
            <td>{['PARTIAL', 'RECEIVED'].includes(po.status) ? <Badge v={po.status} /> : <select disabled={!canEdit} value={po.status} onChange={(e) => api.patch(`purchase-orders/${po.id}/`, { status: e.target.value }).then(load).catch((er) => alert(errText(er)))}>{STATUS.map((s) => <option key={s}>{s}</option>)}</select>}</td>
            <td><div className="btns">{canEdit && <button className="sm" onClick={() => edit(po)}>Edit</button>} <button className="sm sec" onClick={() => openPdf(`purchase-orders/${po.id}/`)}>PDF</button>
              {canEdit && <button className="sm sec" onClick={() => sendDoc(`purchase-orders/${po.id}/`)}>Send</button>}
              {canEdit && po.status !== 'CANCELLED' && po.status !== 'RECEIVED' && <button className="sm" onClick={() => go(`/distributor-invoices?po=${po.id}`)}>Receive invoice</button>}</div></td></tr>))}</tbody></table></div>
      </div>
    </>
  );
}
