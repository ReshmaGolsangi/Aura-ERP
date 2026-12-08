// Accounts dashboard: what needs invoicing, what is outstanding / overdue, upcoming dues.
import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import api, { dmy, inr } from '../api';
import { Empty, Kpi, PageHeader } from '../ui.jsx';

export default function AccountsDashboard() {
  const [d, setD] = useState(null);
  const go = useNavigate();
  useEffect(() => { api.get('accounts/dashboard/').then((r) => setD(r.data)); }, []);
  if (!d) return <p>Loading…</p>;
  return (
    <>
      <PageHeader title="Accounts Dashboard"><button onClick={() => go('/pending-invoices')}>Pending / Completed Invoices</button></PageHeader>
      <div className="grid4">
        <Kpi title="Orders to approve" value={d.awaiting_accounts_approval} sub="Purchase-verified, awaiting you" tone="amber" icon="wallet" />
        <Kpi title="Pending customer invoices" value={d.pending_orders_to_invoice} sub="Goods received, not yet billed" tone="blue" icon="bag" />
        <Kpi title="Completed orders" value={d.completed_orders} sub="Every line fully invoiced" tone="green" icon="bag" />
        <Kpi title="Waiting for goods" value={d.orders_waiting_for_goods} sub="Approved, distributor goods not received" tone="amber" icon="bag" />
        <Kpi title="ORC awaiting Super Admin" value={d.orc_awaiting_approval} sub="Needs Super Admin approval" tone="pink" icon="user" />
        <Kpi title="ORC payable balance" value={inr(d.orc_payable_balance)} sub="Approved ORC not yet paid (cases stay red)" tone="red" icon="wallet" />
        <Kpi title="Outstanding" value={inr(d.outstanding)} sub="All open instalments" tone="purple" icon="chart" />
        <Kpi title="Overdue" value={inr(d.overdue)} sub="Past due date" tone="red" icon="chart" />
        <Kpi title="Invoiced this month" value={inr(d.invoiced_this_month)} tone="teal" icon="wallet" />
        <Kpi title="Collected this month" value={inr(d.collected_this_month)} tone="green" icon="wallet" />
        <Kpi title="Reminder failures (3 days)" value={d.reminder_failures} sub="Check Payment Reminders" tone="pink" icon="user" />
      </div>
      <div className="card"><h3>Dues in the next 7 days</h3>
        {d.upcoming_dues.length === 0 ? <Empty>No upcoming dues.</Empty> :
          <div className="tablewrap"><table><thead><tr><th>Invoice</th><th>Customer</th><th>Due</th><th className="num">Amount</th></tr></thead>
            <tbody>{d.upcoming_dues.map((u, i) => <tr key={i}><td>{u.invoice}</td><td>{u.customer}</td><td>{dmy(u.due_date)}</td><td className="num">{inr(u.amount)}</td></tr>)}</tbody></table></div>}
        <div className="btns" style={{ marginTop: 10 }}><button onClick={() => go('/pending-invoices')}>Open pending invoices</button>
          <button className="sec" onClick={() => go('/order-approvals')}>Order approvals</button></div>
      </div>
    </>
  );
}
