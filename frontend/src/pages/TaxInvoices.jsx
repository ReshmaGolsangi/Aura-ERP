// Customer tax invoices: PDF / send, partial payments (receipts), instalment status, cancel (restores stock).
import React, { useEffect, useState } from 'react';
import api, { dmy, errText, inr, openPdf, sendDoc, today } from '../api';
import { Badge, DateFilter, NO_DATES, PageHeader, cleanParams } from '../ui.jsx';

export default function TaxInvoices({ me }) {
  const canEdit = ['ADMIN', 'ACCOUNTS'].includes(me.role);
  const [rows, setRows] = useState([]);
  const [open, setOpen] = useState(null);
  const [pay, setPay] = useState(null);
  const [err, setErr] = useState('');
  const [dates, setDates] = useState(NO_DATES);          // date / month / year filter on the invoice date
  const load = () => api.get('tax-invoices/', { params: cleanParams(dates) }).then((r) => setRows(r.data));
  useEffect(() => { load(); }, [dates]);

  const savePay = async () => {
    setErr('');
    try {
      const r = await api.post('receipts/', { tax_invoice: pay.id, amount: pay.amount, mode: pay.mode, reference: pay.reference, received_on: pay.received_on });
      setPay(null); load();
      if (window.confirm(`Receipt ${r.data.number} created. Send to customer now (email + WhatsApp)?`)) sendDoc(`receipts/${r.data.id}/`);
    } catch (e) { setErr(errText(e)); }
  };
  const cancel = async (i) => {
    const reason = window.prompt(`Cancel ${i.number}? Stock will be restored. Reason:`); if (!reason) return;
    try { await api.post(`tax-invoices/${i.id}/cancel/`, { reason }); load(); } catch (e) { alert(errText(e)); }
  };

  return (
    <>
      <PageHeader title="Customer Tax Invoices" sub="Create new invoices from Accounts › Pending / Completed Invoices." />
      <DateFilter value={dates} onChange={setDates} />
      {pay && (
        <div className="card flat"><h3>Record payment – {pay.number} (balance {inr(pay.balance)})</h3>
          <div className="grid">
            <div><label>Amount received (partial allowed)</label><input type="number" step="any" value={pay.amount} onChange={(e) => setPay({ ...pay, amount: e.target.value })} /></div>
            <div><label>Mode</label><select value={pay.mode} onChange={(e) => setPay({ ...pay, mode: e.target.value })}>{['NEFT/RTGS', 'UPI', 'CHEQUE', 'CASH', 'CARD'].map((m) => <option key={m}>{m}</option>)}</select></div>
            <div><label>UTR / Cheque no.</label><input value={pay.reference} onChange={(e) => setPay({ ...pay, reference: e.target.value })} /></div>
            <div><label>Received on</label><input type="date" value={pay.received_on} onChange={(e) => setPay({ ...pay, received_on: e.target.value })} /></div>
          </div>
          <p className="err">{err}</p><button onClick={savePay}>Save receipt</button> <button className="sec" onClick={() => setPay(null)}>Cancel</button>
        </div>)}
      <div className="card"><div className="tablewrap"><table>
        <thead><tr><th>Invoice</th><th>Customer</th><th>Date</th><th>Due</th><th className="num">Total</th><th className="num">Paid</th><th className="num">Balance</th><th>Status</th><th /></tr></thead>
        <tbody>{rows.map((i) => (
          <React.Fragment key={i.id}>
            <tr><td>{i.number}</td><td>{i.customer_name}<div className="muted">PO {i.customer_po_number}</div></td><td>{dmy(i.invoice_date)}</td><td>{dmy(i.due_date)}</td>
              <td className="num">{inr(i.grand_total)}</td><td className="num">{inr(i.paid)}</td><td className="num">{inr(i.balance)}</td><td><Badge v={i.status} /></td>
              <td><div className="btns">
                <button className="sm sec" onClick={() => setOpen(open === i.id ? null : i.id)}>Schedule</button>
                <button className="sm sec" onClick={() => openPdf(`tax-invoices/${i.id}/`)}>PDF</button>
                {canEdit && i.status === 'ISSUED' && <button className="sm sec" onClick={() => sendDoc(`tax-invoices/${i.id}/`)}>Send</button>}
                {canEdit && i.status === 'ISSUED' && Number(i.balance) > 0 && <button className="sm" onClick={() => { setErr(''); setPay({ id: i.id, number: i.number, balance: i.balance, amount: i.balance, mode: 'NEFT/RTGS', reference: '', received_on: today() }); }}>Record payment</button>}
                {canEdit && i.status === 'ISSUED' && Number(i.paid) === 0 && <button className="sm del" onClick={() => cancel(i)}>Cancel</button>}
              </div></td></tr>
            {open === i.id && <tr><td colSpan={9}><table><thead><tr><th>Instalment</th><th>Due date</th><th className="num">Amount</th><th className="num">Paid</th><th className="num">Outstanding</th></tr></thead>
              <tbody>{i.installments.map((x) => <tr key={x.id}><td>{x.label}</td><td>{dmy(x.due_date)}</td><td className="num">{inr(x.amount)}</td><td className="num">{inr(x.paid)}</td><td className="num">{inr(x.outstanding)}</td></tr>)}</tbody></table></td></tr>}
          </React.Fragment>))}</tbody></table></div></div>
    </>
  );
}
