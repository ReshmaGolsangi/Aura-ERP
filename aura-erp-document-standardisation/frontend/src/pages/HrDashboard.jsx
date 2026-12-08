// HRM dashboard (layout follows the supplied reference): KPI cards, department distribution, quick actions,
// employees on leave and missing attendance today.
import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import api, { dmy } from '../api';
import { Empty, Kpi, PageHeader } from '../ui.jsx';

const COLORS = ['#3b82f6', '#10b981', '#f59e0b', '#8b5cf6', '#ef4444', '#06b6d4', '#ec4899'];

export default function HrDashboard() {
  const [d, setD] = useState(null);
  const go = useNavigate();
  useEffect(() => { api.get('hr/dashboard/').then((r) => setD(r.data)); }, []);
  if (!d) return <p>Loading…</p>;
  const max = Math.max(1, ...d.department_distribution.map((x) => x.count));
  const quick = [['Add New Employee', '/hr/employees'], ['Mark Attendance', '/hr/attendance'], ['Apply for Leave', '/hr/leave'],
    ['Process Payroll', '/hr/payroll'], ['Create Promotion', '/hr/promotions'], ['Performance Review', '/hr/performance']];
  return (
    <>
      <PageHeader title="HRM Dashboard" />
      <div className="grid4">
        <Kpi title="Total Employees" value={d.total_employees} sub="Active employees" tone="blue" icon="users" />
        <Kpi title="Present Today" value={d.present_today} sub={`${d.attendance_rate}% attendance rate`} tone="green" icon="user" />
        <Kpi title="Absent Today" value={d.absent_today} sub="Marked absent" tone="red" icon="user" />
        <Kpi title="On Leave" value={d.on_leave} sub={`${d.pending_leave_approvals} pending approvals`} tone="purple" icon="grid" />
        <Kpi title="Total Branch" value={d.branches} sub="Active branches" tone="teal" icon="bag" />
        <Kpi title="Total Department" value={d.departments} sub="Across all branches" tone="indigo" icon="grid" />
        <Kpi title="Total Promotions" value={d.promotions_this_year} sub="This year" tone="green" icon="chart" />
        <Kpi title="Terminations" value={d.terminations_this_month} sub="This month" tone="red" icon="chart" />
      </div>
      <div className="two">
        <div className="card"><h3>Department Distribution</h3>
          {d.department_distribution.length === 0 && <Empty>No employees yet.</Empty>}
          {d.department_distribution.map((x, i) => (
            <div className="bar-row" key={x.department}><div className="l"><span>{x.department}</span><b>{x.count}</b></div>
              <div className="bar"><i style={{ width: `${(x.count / max) * 100}%`, background: COLORS[i % COLORS.length] }} /></div></div>))}
        </div>
        <div className="card"><h3>Quick Actions</h3>
          {quick.map(([l, to]) => <button key={l} className="quick" onClick={() => go(to)}>{l}</button>)}
        </div>
        <div className="card"><h3>Employees on Leave</h3>
          {d.employees_on_leave.length === 0 && <Empty>Nobody on leave today.</Empty>}
          {d.employees_on_leave.map((e) => <div className="item-card" key={e.staff_id}><div><b>{e.name}</b><div className="muted">{e.leave_type}</div></div><span className="muted">{e.days} days</span></div>)}
        </div>
        <div className="card"><h3>Missing Attendance Today</h3>
          {d.missing_attendance.length === 0 && <Empty>Everyone is marked.</Empty>}
          {d.missing_attendance.map((e) => <div className="item-card" key={e.staff_id}><div><b>{e.name}</b><div className="muted">{e.staff_id}</div></div></div>)}
        </div>
        {d.expiring_documents.length > 0 && <div className="card"><h3>Documents expiring in 30 days</h3>
          {d.expiring_documents.map((x, i) => <div className="item-card" key={i}><div><b>{x.title}</b><div className="muted">{x.employee}</div></div><span className="muted">{dmy(x.expiry_date)}</span></div>)}</div>}
      </div>
    </>
  );
}
