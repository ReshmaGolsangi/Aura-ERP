// Cases = approved Order Approval Forms followed through to cash.
// A case is CLOSED only when: all goods invoiced + customer paid in full + every ORC approved and fully paid.
// A case turns RED while any ORC is not yet fully paid (or not yet approved).
import React, { useEffect, useState } from 'react';
import api, { dmy, errText, inr } from '../api';
import { Badge, DateFilter, NO_DATES, PageHeader, cleanParams } from '../ui.jsx';

export default function Cases() {
  const [d, setD] = useState({ rows: [], counts: { red: 0, open: 0, closed: 0 } });
  const [state, setState] = useState('');
  const [dates, setDates] = useState(NO_DATES);
  const [open, setOpen] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => {
    api.get('cases/', { params: { ...cleanParams(dates), ...(state ? { state } : {}) } }).then((r) => { setD(r.data); setErr(''); }).catch((e) => setErr(errText(e)));
  }, [dates, state]);
  const tabs = [['', 'All'], ['red', `Red – ORC unpaid (${d.counts.red})`], ['open', `Open (${d.counts.open})`], ['closed', `Closed (${d.counts.closed})`]];
  return (
    <>
      <PageHeader title="Cases – Open / Closed" sub="A case stays open, and red while an ORC is unpaid, until goods are invoiced, the customer has paid and the ORC is fully paid." />
      <div className="btns">{tabs.map(([k, l]) => <button key={k} className={state === k ? '' : 'sec'} onClick={() => setState(k)}>{l}</button>)}</div>
      <DateFilter value={dates} onChange={setDates} />
      <p className="err">{err}</p>
      <div className="card"><div className="tablewrap"><table>
        <thead><tr><th>Case</th><th>Customer / project</th><th className="num">Invoiced</th><th className="num">Customer balance</th><th className="num">ORC net</th><th className="num">ORC paid</th><th className="num">ORC balance</th><th>State</th><th /></tr></thead>
        <tbody>{d.rows.map((r) => (
          <React.Fragment key={r.order}>
            <tr className={r.red ? 'case-red' : ''}><td>{r.number}<div className="muted">{dmy(r.created_at)}</div></td><td>{r.customer}<div className="muted">{r.project}</div></td>
              <td className="num">{inr(r.invoiced_total)}</td><td className="num">{inr(r.receivable_balance)}</td><td className="num">{inr(r.orc_net_payable)}</td><td className="num">{inr(r.orc_paid)}</td><td className="num">{inr(r.orc_balance)}</td>
              <td>{r.red ? <Badge v="red" label="OPEN · ORC UNPAID" /> : <Badge v={r.state} label={r.closed ? `CLOSED ${dmy(r.closed_on)}` : 'OPEN'} />}</td>
              <td>{r.reasons.length > 0 && <button className="sm sec" onClick={() => setOpen(open === r.order ? null : r.order)}>Why open?</button>}</td></tr>
            {open === r.order && <tr><td colSpan={9}><ul className="reasons">{r.reasons.map((x, i) => <li key={i}>{x}</li>)}</ul></td></tr>}
          </React.Fragment>))}
          {d.rows.length === 0 && <tr><td colSpan={9} className="muted">No cases found.</td></tr>}</tbody></table></div></div>
    </>
  );
}
