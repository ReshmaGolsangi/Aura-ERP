// Stock on hand (from the stock ledger) + movement history. Super Admin can post a correction.
import React, { useEffect, useState } from 'react';
import api, { dmy, errText } from '../api';
import { Badge, PageHeader } from '../ui.jsx';

export default function Stock({ me }) {
  const [rows, setRows] = useState([]);
  const [led, setLed] = useState([]);
  const [prod, setProd] = useState('');
  const load = () => api.get('stock/').then((r) => setRows(r.data));
  const loadLedger = (p) => api.get('stock/ledger/', { params: p ? { product: p } : {} }).then((r) => setLed(r.data));
  useEffect(() => { load(); loadLedger(''); }, []);
  const adjust = async (r) => {
    const qty = window.prompt(`Adjust stock of ${r.code} (use - for decrease)`); if (!qty) return;
    const reason = window.prompt('Reason (e.g. physical count)') || 'Manual adjustment';
    try { await api.post('stock/adjust/', { product: r.product, qty, reason }); load(); loadLedger(prod); } catch (e) { alert(errText(e)); }
  };
  return (
    <>
      <PageHeader title="Stock" sub="Up on distributor invoice receipt · down on customer tax invoice · cancelled invoices restore stock." />
      <div className="card"><div className="tablewrap"><table>
        <thead><tr><th>Code</th><th>Product</th><th className="num">Received</th><th className="num">Sold</th><th className="num">On hand</th><th /></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.product}><td>{r.code}</td><td>{r.name}</td><td className="num">{Number(r.inward)}</td><td className="num">{Number(r.outward)}</td>
          <td className="num"><b>{Number(r.on_hand)}</b></td>
          <td><div className="btns"><button className="sm sec" onClick={() => { setProd(r.product); loadLedger(r.product); }}>Ledger</button>
            {me.role === 'ADMIN' && <button className="sm" onClick={() => adjust(r)}>Adjust</button>}</div></td></tr>)}</tbody></table></div></div>
      <div className="card"><h3>Stock movements {prod && <button className="sm sec" onClick={() => { setProd(''); loadLedger(''); }}>show all</button>}</h3>
        <div className="tablewrap"><table><thead><tr><th>Date</th><th>Product</th><th>Type</th><th className="num">Qty</th><th>Reference</th></tr></thead>
          <tbody>{led.map((m) => <tr key={m.id}><td>{dmy(m.moved_at)}</td><td>{m.product_code}</td><td><Badge v={m.kind === 'IN' ? 'received' : m.kind === 'OUT' ? 'sent' : 'skipped'} label={m.kind_label} /></td>
            <td className="num">{Number(m.qty) > 0 ? '+' : ''}{Number(m.qty)}</td><td>{m.reference}</td></tr>)}</tbody></table></div></div>
    </>
  );
}
