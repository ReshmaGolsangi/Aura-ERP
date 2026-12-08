// Reports: GST payable/receivable, profit (excluding GST), receivables ageing. All exportable to CSV (opens in Excel).
import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import api, { dmy, downloadCsv, errText, inr } from '../api';
import { Kpi, PageHeader } from '../ui.jsx';

const fyStart = () => { const d = new Date(); const y = d.getMonth() >= 3 ? d.getFullYear() : d.getFullYear() - 1; return `${y}-04-01`; };
const iso = () => new Date().toISOString().slice(0, 10);

export default function Reports({ tab }) {
  const go = useNavigate();
  const [from, setFrom] = useState(fyStart());
  const [to, setTo] = useState(iso());
  const [d, setD] = useState(null);
  const [err, setErr] = useState('');
  const run = () => { setErr(''); setD(null); api.get(`reports/${tab}/`, { params: tab === 'receivables' ? {} : { from, to } }).then((r) => setD(r.data)).catch((e) => setErr(errText(e))); };
  useEffect(run, [tab]);
  const Tabs = (
    <div className="tabs">{[['gst', 'GST'], ['profit', 'Profit'], ['receivables', 'Receivables']].map(([k, l]) => <button key={k} className={tab === k ? 'on' : ''} onClick={() => go(`/reports/${k}`)}>{l}</button>)}</div>
  );
  const Range = tab !== 'receivables' && (
    <div className="row" style={{ marginBottom: 12 }}>
      <div><label>From</label><input type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></div>
      <div><label>To</label><input type="date" value={to} onChange={(e) => setTo(e.target.value)} /></div><button onClick={run}>Apply</button></div>);
  const GstTable = ({ rows, title, name }) => (
    <div className="card"><div className="row" style={{ justifyContent: 'space-between' }}><h3>{title}</h3><button className="sm sec" onClick={() => downloadCsv(rows, name)}>Export CSV</button></div>
      <div className="tablewrap"><table><thead><tr><th>Number</th><th>Date</th><th>Party</th><th>GSTIN</th><th className="num">Taxable</th><th className="num">CGST</th><th className="num">SGST</th><th className="num">IGST</th><th className="num">Total GST</th></tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}><td>{r.number}</td><td>{dmy(r.date)}</td><td>{r.party}</td><td>{r.gstin}</td><td className="num">{inr(r.taxable)}</td><td className="num">{inr(r.cgst)}</td><td className="num">{inr(r.sgst)}</td><td className="num">{inr(r.igst)}</td><td className="num">{inr(r.gst)}</td></tr>)}</tbody></table></div></div>);

  return (
    <>
      <PageHeader title="Reports" />{Tabs}{Range}<p className="err">{err}</p>
      {!d && !err && <p>Loading…</p>}
      {d && tab === 'gst' && <>
        <div className="grid4">
          <Kpi title="Output GST (on sales)" value={inr(d.output_gst)} tone="blue" icon="chart" />
          <Kpi title="Input GST (on purchases)" value={inr(d.input_gst)} tone="teal" icon="chart" />
          <Kpi title="GST payable" value={inr(d.payable)} sub="Output − Input, when positive" tone="red" icon="wallet" />
          <Kpi title="GST receivable" value={inr(d.receivable)} sub="Input credit, when Output < Input" tone="green" icon="wallet" />
        </div>
        <GstTable rows={d.output} title="Sales – customer tax invoices (output GST)" name="gst-output.csv" />
        <GstTable rows={d.input} title="Purchases – distributor invoices (input GST)" name="gst-input.csv" />
      </>}
      {d && tab === 'profit' && <>
        <div className="grid4">
          <Kpi title="Sales (ex-GST)" value={inr(d.sales)} tone="blue" icon="chart" />
          <Kpi title="Purchase cost of items sold" value={inr(d.cost)} tone="amber" icon="bag" />
          <Kpi title="Profit (ex-GST)" value={inr(d.profit)} tone="green" icon="wallet" />
          <Kpi title="Margin" value={`${d.margin}%`} tone="purple" icon="chart" />
        </div>
        <div className="card"><div className="row" style={{ justifyContent: 'space-between' }}><h3>Invoice-wise profit (GST excluded)</h3><button className="sm sec" onClick={() => downloadCsv(d.rows, 'profit.csv')}>Export CSV</button></div>
          <div className="tablewrap"><table><thead><tr><th>Invoice</th><th>Date</th><th>Customer</th><th className="num">Sales</th><th className="num">Cost</th><th className="num">Profit</th><th className="num">Margin %</th></tr></thead>
            <tbody>{d.rows.map((r) => <tr key={r.number}><td>{r.number}</td><td>{dmy(r.date)}</td><td>{r.customer}</td><td className="num">{inr(r.sales)}</td><td className="num">{inr(r.cost)}</td><td className="num">{inr(r.profit)}</td><td className="num">{r.margin}</td></tr>)}</tbody></table></div></div>
      </>}
      {d && tab === 'receivables' && <>
        <div className="grid4"><Kpi title="Total outstanding" value={inr(d.total)} tone="purple" icon="wallet" />
          {['Not due', '1-30', '31-60', '60+'].map((b, i) => <Kpi key={b} title={b === 'Not due' ? 'Not yet due' : `Overdue ${b} days`} value={inr(d.buckets[b] || 0)} tone={['green', 'amber', 'pink', 'red'][i]} icon="chart" />)}</div>
        <div className="card"><div className="row" style={{ justifyContent: 'space-between' }}><h3>Outstanding invoices</h3><button className="sm sec" onClick={() => downloadCsv(d.rows, 'receivables.csv')}>Export CSV</button></div>
          <div className="tablewrap"><table><thead><tr><th>Invoice</th><th>Customer</th><th>Invoice date</th><th>Next due</th><th className="num">Total</th><th className="num">Paid</th><th className="num">Balance</th><th className="num">Days overdue</th></tr></thead>
            <tbody>{d.rows.map((r) => <tr key={r.number}><td>{r.number}</td><td>{r.customer}</td><td>{dmy(r.invoice_date)}</td><td>{dmy(r.due_date)}</td><td className="num">{inr(r.total)}</td><td className="num">{inr(r.paid)}</td><td className="num">{inr(r.balance)}</td><td className="num">{r.days_overdue}</td></tr>)}</tbody></table></div></div>
      </>}
    </>
  );
}
