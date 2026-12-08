// Automated payment reminders: rules, "run now" button and the sent/skipped/failed log.
import React, { useEffect, useState } from 'react';
import api, { errText } from '../api';
import { Badge, PageHeader } from '../ui.jsx';

export default function Reminders() {
  const [logs, setLogs] = useState([]);
  const [msg, setMsg] = useState('');
  const load = () => api.get('reminder-logs/').then((r) => setLogs(r.data));
  useEffect(() => { load(); }, []);
  const run = async (dry) => {
    setMsg('Running…');
    try {
      const r = await api.post('reminders/run/', { dry_run: dry });
      setMsg(`${dry ? 'DRY RUN – ' : ''}Checked ${r.data.checked} open instalment(s): ${r.data.sent} sent, ${r.data.skipped} skipped, ${r.data.failed} failed.\n${r.data.details.join('\n')}`);
      load();
    } catch (e) { setMsg(errText(e)); }
  };
  return (
    <>
      <PageHeader title="Payment Reminders" sub="E-mail + WhatsApp, driven by each tax invoice's instalment due dates.">
        <button className="sec" onClick={() => run(true)}>Dry run</button><button onClick={() => run(false)}>Send due reminders now</button>
      </PageHeader>
      <div className="card"><h3>Rules</h3>
        <p>Sent automatically 5, 4, 3 and 2 days before each due date, on the due date, and then twice a day (morning and evening) while the instalment stays unpaid. A slot is never sent twice.</p>
        <p className="muted">Automatic sending needs the scheduled task: run <b>SETUP_REMINDER_SCHEDULER.bat</b> once (09:00 and 17:00 daily). Without WhatsApp API keys the WhatsApp row shows "Skipped" with a click-to-chat link.</p>
        {msg && <pre className="err" style={{ color: '#1b2a3d' }}>{msg}</pre>}
      </div>
      <div className="card"><div className="tablewrap"><table>
        <thead><tr><th>Sent at</th><th>Invoice</th><th>Customer</th><th>Due date</th><th>Slot</th><th>Channel</th><th>Result</th><th>Detail</th></tr></thead>
        <tbody>{logs.map((l) => <tr key={l.id}><td>{new Date(l.sent_at).toLocaleString('en-IN')}</td><td>{l.invoice_number}</td><td>{l.customer_name}</td><td>{l.due_date}</td>
          <td>{l.slot}</td><td>{l.channel}</td><td><Badge v={l.status} /></td><td className="muted">{l.detail}</td></tr>)}</tbody></table></div></div>
    </>
  );
}
