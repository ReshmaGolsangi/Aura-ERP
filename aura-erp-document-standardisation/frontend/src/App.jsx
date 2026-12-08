// App shell: login guard, grouped sidebar menu (role-aware), top bar with breadcrumb, and all routes.
import React, { useEffect, useMemo, useState } from 'react';
import { Link, NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import api from './api';
import { Icon } from './ui.jsx';
import Login from './pages/Login.jsx';
import Dashboard from './pages/Dashboard.jsx';
import HrDashboard from './pages/HrDashboard.jsx';
import AccountsDashboard from './pages/AccountsDashboard.jsx';
import Quotations from './pages/Quotations.jsx';
import CrudPage from './pages/CrudPage.jsx';
import Billing from './pages/Billing.jsx';
import PurchaseOrders from './pages/PurchaseOrders.jsx';
import OrderApprovals from './pages/OrderApprovals.jsx';
import DistributorInvoices from './pages/DistributorInvoices.jsx';
import Stock from './pages/Stock.jsx';
import PendingInvoices from './pages/PendingInvoices.jsx';
import TaxInvoices from './pages/TaxInvoices.jsx';
import Reminders from './pages/Reminders.jsx';
import Reports from './pages/Reports.jsx';
import Orcs from './pages/Orcs.jsx';
import Cases from './pages/Cases.jsx';
import OrcReports from './pages/OrcReports.jsx';
import * as C from './configs.js';

const SALES = ['SALES', 'SALES_MANAGER'];
const ALL = undefined; // undefined roles = every logged-in user

// One table drives BOTH the sidebar and the routes. roles: who sees it (ADMIN always sees everything).
const MENU = [
  { label: 'Dashboard', icon: 'grid', items: [
    { label: 'Sales Dashboard', to: '/', roles: SALES, el: (me) => <Dashboard me={me} /> },
    { label: 'Accounts Dashboard', to: '/accounts-dashboard', roles: ['ACCOUNTS'], el: () => <AccountsDashboard /> },
    { label: 'HRM Dashboard', to: '/hr-dashboard', roles: ['HR'], el: () => <HrDashboard /> }] },
  { label: 'Sales', icon: 'cart', items: [
    { label: 'Customers', to: '/customers', roles: [...SALES, 'ACCOUNTS', 'PURCHASE_MANAGER'], el: (me) => <CrudPage cfg={C.customerCfg} me={me} /> },
    { label: 'Quotations', to: '/quotations', roles: SALES, el: (me) => <Quotations me={me} /> },
    { label: 'Order Approvals', to: '/order-approvals', roles: [...SALES, 'PURCHASE_MANAGER', 'ACCOUNTS'], el: (me) => <OrderApprovals me={me} /> },
    { label: 'Targets', to: '/targets', roles: [], el: (me) => <CrudPage cfg={C.targetCfg} me={me} /> }] },
  { label: 'Purchase', icon: 'bag', items: [
    { label: 'Distributors', to: '/distributors', roles: ['PURCHASE_MANAGER', 'ACCOUNTS'], el: (me) => <CrudPage cfg={C.distributorCfg} me={me} /> },
    { label: 'Distributor Products', to: '/distributor-products', roles: ['PURCHASE_MANAGER', 'ACCOUNTS'], el: (me) => <CrudPage cfg={C.distProductCfg} me={me} /> },
    { label: 'Purchase Orders', to: '/purchase-orders', roles: ['PURCHASE_MANAGER', 'ACCOUNTS'], el: (me) => <PurchaseOrders me={me} /> },
    { label: 'Distributor Invoices', to: '/distributor-invoices', roles: ['PURCHASE_MANAGER', 'ACCOUNTS'], el: (me) => <DistributorInvoices me={me} /> },
    { label: 'Stock', to: '/stock', roles: ['PURCHASE_MANAGER', 'ACCOUNTS'], el: (me) => <Stock me={me} /> }] },
  { label: 'Accounts', icon: 'wallet', items: [
    { label: 'Pending / Completed Invoices', to: '/pending-invoices', roles: ['ACCOUNTS'], el: () => <PendingInvoices /> },
    { label: 'Tax Invoices', to: '/tax-invoices', roles: [...SALES, 'ACCOUNTS'], el: (me) => <TaxInvoices me={me} /> },
    { label: 'Proforma & Receipts', to: '/billing', roles: [...SALES, 'ACCOUNTS'], el: () => <Billing /> },
    { label: 'Payment Reminders', to: '/reminders', roles: ['ACCOUNTS'], el: () => <Reminders /> },
    { label: 'Cases (Open / Closed)', to: '/cases', roles: ['ACCOUNTS'], el: () => <Cases /> },
    { label: 'ORC (Commission)', to: '/orcs', roles: ['ACCOUNTS'], el: (me) => <Orcs me={me} /> },
    { label: 'ORC Master (PAN)', to: '/orc-master', roles: ['ACCOUNTS'], el: (me) => <CrudPage cfg={C.orcRecipientCfg} me={me} /> }] },
  { label: 'Reports', icon: 'chart', items: [
    { label: 'GST Report', to: '/reports/gst', roles: ['ACCOUNTS'], el: () => <Reports tab="gst" /> },
    { label: 'Profit Report', to: '/reports/profit', roles: ['ACCOUNTS'], el: () => <Reports tab="profit" /> },
    { label: 'Receivables', to: '/reports/receivables', roles: ['ACCOUNTS'], el: () => <Reports tab="receivables" /> },
    { label: 'ORC Reports', to: '/reports/orc', roles: ['ACCOUNTS'], el: () => <OrcReports /> }] },
  { label: 'HR', icon: 'users', items: [
    { label: 'Employees', to: '/hr/employees', roles: ['HR'], el: (me) => <CrudPage cfg={C.hrEmployeeCfg} me={me} /> },
    { label: 'Attendance', to: '/hr/attendance', roles: ['HR'], el: (me) => <CrudPage cfg={C.attendanceCfg} me={me} /> },
    { label: 'Leave', to: '/hr/leave', roles: ['HR'], el: (me) => <CrudPage cfg={C.leaveCfg} me={me} /> },
    { label: 'Payroll', to: '/hr/payroll', roles: ['HR'], el: (me) => <CrudPage cfg={C.payrollCfg} me={me} /> },
    { label: 'Promotions', to: '/hr/promotions', roles: ['HR'], el: (me) => <CrudPage cfg={C.promotionCfg} me={me} /> },
    { label: 'Performance', to: '/hr/performance', roles: ['HR'], el: (me) => <CrudPage cfg={C.performanceCfg} me={me} /> },
    { label: 'Documents', to: '/hr/documents', roles: ['HR'], el: (me) => <CrudPage cfg={C.documentCfg} me={me} /> },
    { label: 'Branches', to: '/hr/branches', roles: ['HR'], el: (me) => <CrudPage cfg={C.branchCfg} me={me} /> },
    { label: 'Departments', to: '/hr/departments', roles: ['HR'], el: (me) => <CrudPage cfg={C.departmentCfg} me={me} /> },
    { label: 'Leave Types', to: '/hr/leave-types', roles: ['HR'], el: (me) => <CrudPage cfg={C.leaveTypeCfg} me={me} /> }] },
  { label: 'Settings', icon: 'cog', items: [
    { label: 'Products', to: '/products', roles: [...SALES, 'PURCHASE_MANAGER', 'ACCOUNTS'], el: (me) => <CrudPage cfg={C.productCfg} me={me} /> },
    { label: 'Staff Logins & Hierarchy', to: '/staff', roles: [], el: (me) => <CrudPage cfg={C.staffCfg} me={me} /> }] },
];

const allowed = (item, role) => role === 'ADMIN' || item.roles === ALL || item.roles.includes(role);
const HOME = { SALES: '/', SALES_MANAGER: '/', ADMIN: '/', PURCHASE_MANAGER: '/order-approvals', ACCOUNTS: '/accounts-dashboard', HR: '/hr-dashboard' };

export default function App() {
  const [me, setMe] = useState(null);
  const [open, setOpen] = useState({});
  const [q, setQ] = useState('');
  const [drawer, setDrawer] = useState(false);
  const loc = useLocation();
  const token = localStorage.getItem('token');
  useEffect(() => { if (token) api.get('me/').then((r) => setMe(r.data)); }, [token]);
  useEffect(() => setDrawer(false), [loc.pathname]);

  const menu = useMemo(() => (me ? MENU.map((g) => ({ ...g, items: g.items.filter((i) => allowed(i, me.role)) })).filter((g) => g.items.length) : []), [me]);
  if (!token) return <Routes><Route path="*" element={<Login />} /></Routes>;
  if (!me) return <p style={{ padding: 20 }}>Loading…</p>;

  const logout = () => { localStorage.clear(); window.location.href = '/login'; };
  const flat = menu.flatMap((g) => g.items.map((i) => ({ ...i, group: g.label })));
  const current = flat.find((i) => (i.to === '/' ? loc.pathname === '/' : loc.pathname.startsWith(i.to)));
  const term = q.trim().toLowerCase();

  return (
    <div className="shell">
      <aside className={`sidebar ${drawer ? 'open' : ''}`}>
        <Link to={HOME[me.role] || '/'} className="side-logo"><img src="/aura-logo.png" alt="Aura" /><b>Aura ERP</b></Link>
        <div className="side-search"><Icon name="search" size={15} /><input placeholder="Search menu…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <div className="side-scroll">
          {menu.map((g) => {
            const items = term ? g.items.filter((i) => i.label.toLowerCase().includes(term)) : g.items;
            if (!items.length) return null;
            const active = g.items.some((i) => current && current.to === i.to);
            const isOpen = term || open[g.label] === undefined ? (term ? true : active) : open[g.label];
            return (
              <div key={g.label}>
                <button className={`grp-btn ${isOpen ? 'open' : ''} ${active ? 'has-active' : ''}`} onClick={() => setOpen({ ...open, [g.label]: !isOpen })}>
                  <Icon name={g.icon} /> {g.label} <span className="chev"><Icon name="chevron" size={15} /></span>
                </button>
                {isOpen && <div className="sub">{items.map((i) => <NavLink key={i.to} to={i.to} end={i.to === '/'}>{i.label}</NavLink>)}</div>}
              </div>
            );
          })}
        </div>
      </aside>
      <div className={`backdrop ${drawer ? 'show' : ''}`} onClick={() => setDrawer(false)} />
      <div className="main-col">
        <header className="topbar">
          <button className="burger" onClick={() => setDrawer(!drawer)} aria-label="Menu"><Icon name="menu" /></button>
          <span className="crumb">{current?.group || 'Aura'} › <b>{current?.label || 'Home'}</b></span>
          <span className="sp" />
          <div className="who"><span className="avatar">{(me.name || '?')[0].toUpperCase()}</span><span>{me.name}</span>
            <button className="sec sm" onClick={logout}>Logout</button></div>
        </header>
        <main className="content">
          <Routes>
            {flat.map((i) => <Route key={i.to} path={i.to} element={i.el(me)} />)}
            <Route path="*" element={<Navigate to={HOME[me.role] || '/'} />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}
