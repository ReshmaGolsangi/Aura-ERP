// ORC reports: case-wise, recipient-wise, monthly, quarterly and yearly (Indian financial year Apr-Mar).
// Counts APPROVED ORCs by approval date; shows gross, TDS, net payable, paid and balance. Exports to CSV (Excel).
import React, { useEffect, useState } from 'react';
import api, { downloadCsv, errText, inr } from '../api';
import { DateFilter, NO_DATES, PageHeader, cleanParams } from '../ui.jsx';

const GROUPS = [['case', 'Case-wise'], ['recipient', 'Recipient-wise'], ['month', 'Monthly'], ['quarter', 'Quarterly'], ['year', 'Yearly']];

export default function OrcReports() {
  const [group, setGroup] = useState('case');
  const [dates, setDates] = useState(NO_DATES);
  const [recipient, setRecipient] = useState('');
  const [recipients, setRecipients] = useState([]);
  const [d, setD] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => { api.get('orc-recipients/').then((r) => setRecipients(r.data)); }, []);
  useEffect(() => {
    setErr(''); setD(null);
    api.get('reports/orc/', { params: { group, ...cleanParams(dates), ...(recipient ? { recipient } : {}) } }).then((r) => setD(r.data)).catch((e) => setErr(errText(e)));
  }, [group, dates, recipient]);
  const head = { case: 'Case', recipient: 'PAN', month: 'Month', quarter: 'FY quarter', year: 'Financial year' }[group];
  const csv = () => downloadCsv(d.rows.map((r) => ({ [head]: r.key, Detail: r.label, ORCs: r.orc_count, Gross: r.gross, TDS: r.tds, 'Net payable': r.net, Paid: r.paid, Balance: r.balance })), `orc-${group}.csv`);
  return (
    <>
      <PageHeader title="ORC Reports" sub="Approved ORCs by approval date. Quarter and year follow the financial year (April–March)." />
      <div className="btns">{GROUPS.map(([k, l]) => <button key={k} className={group === k ? '' : 'sec'} onClick={() => setGroup(k)}>{l}</button>)}</div>
      <DateFilter value={dates} onChange={setDates} />
      <div className="row" style={{ marginBottom: 10 }}><div><label>Recipient</label><select value={recipient} onChange={(e) => setRecipient(e.target.value)}>
        <option value="">All recipients</option>{recipients.map((r) => <option key={r.id} value={r.id}>{r.name} ({r.pan})</option>)}</select></div></div>
      <p className="err">{err}</p>
      {!d && !err && <p>Loading…</p>}
      {d && <div className="card"><div className="row" style={{ justifyContent: 'space-between' }}><h3>{GROUPS.find(([k]) => k === group)[1]} ORC report</h3><button className="sm sec" onClick={csv} disabled={!d.rows.length}>Export CSV</button></div>
        <div className="tablewrap"><table><thead><tr><th>{head}</th><th>Detail</th><th className="num">ORCs</th><th className="num">Gross</th><th className="num">TDS</th><th className="num">Net payable</th><th className="num">Paid</th><th className="num">Balance</th></tr></thead>
          <tbody>{d.rows.map((r) => <tr key={r.key}><td>{r.key}</td><td>{r.label}</td><td className="num">{r.orc_count}</td><td className="num">{inr(r.gross)}</td><td className="num">{inr(r.tds)}</td><td className="num">{inr(r.net)}</td><td className="num">{inr(r.paid)}</td><td className="num">{inr(r.balance)}</td></tr>)}
            {d.rows.length === 0 && <tr><td colSpan={8} className="muted">No approved ORCs in this selection.</td></tr>}
            {d.rows.length > 0 && <tr className="tot"><td colSpan={2}>Total</td><td className="num">{d.total.orc_count}</td><td className="num">{inr(d.total.gross)}</td><td className="num">{inr(d.total.tds)}</td><td className="num">{inr(d.total.net)}</td><td className="num">{inr(d.total.paid)}</td><td className="num">{inr(d.total.balance)}</td></tr>}</tbody></table></div></div>}
    </>
  );
}
