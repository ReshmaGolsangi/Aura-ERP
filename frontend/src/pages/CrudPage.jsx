// Generic master screen (list + add + edit + delete) driven by a config object (see ../configs.js).
//  cfg.editRoles  roles (besides Admin) that may change data; everyone else gets a read-only list
//  cfg.toolbar    extra header buttons    [{label, run(api, reload)}]
//  cfg.actions    extra per-row buttons   [{label, cls, show(row), run(api, row, reload)}]
//  field.default may be a function (e.g. today's date).
import React, { useEffect, useState } from 'react';
import api, { errText } from '../api';
import { Badge, PageHeader } from '../ui.jsx';

const defaultOf = (f) => (typeof f.default === 'function' ? f.default() : f.default ?? (f.type === 'checkbox' ? false : ''));
const NULLABLE = (f) => f.type === 'date' || f.type === 'time' || f.type === 'number' || f.lookup;

export default function CrudPage({ cfg, me }) {
  const canEdit = me.role === 'ADMIN' || (cfg.editRoles || []).includes(me.role);
  const blank = () => Object.fromEntries(cfg.fields.map((f) => [f.name, defaultOf(f)]));
  const [rows, setRows] = useState([]);
  const [lookups, setLookups] = useState({});
  const [form, setForm] = useState(null);
  const [err, setErr] = useState('');

  const load = () => api.get(cfg.endpoint + '/').then((r) => setRows(r.data));
  // Lookup lists (managers, employees, ...) are refreshed whenever a form opens so brand-new records appear.
  const loadLookups = () => Promise.all(cfg.fields.filter((f) => f.lookup).map((f) =>
    api.get(f.lookup + '/').then((r) => {
      const values = f.lookupRole ? r.data.filter((x) => x.role === f.lookupRole) : r.data;
      setLookups((cur) => ({ ...cur, [f.name]: values }));
    })));
  useEffect(() => { setForm(null); load(); loadLookups(); }, [cfg.endpoint]);

  const save = async () => {
    setErr('');
    const body = { ...form };
    if (form.id && !body.password) delete body.password;                     // never blank-out a password
    cfg.fields.forEach((f) => { if (NULLABLE(f) && body[f.name] === '') body[f.name] = null; });   // '' is not a valid date/number/FK
    try {
      if (form.id) await api.patch(`${cfg.endpoint}/${form.id}/`, body);
      else await api.post(cfg.endpoint + '/', body);
      setForm(null); await load(); await loadLookups();
    } catch (e) { setErr(errText(e)); }
  };
  const del = async (r) => {
    if (!window.confirm('Delete this record?')) return;
    try { await api.delete(`${cfg.endpoint}/${r.id}/`); load(); }
    catch { alert('Cannot delete: record is in use elsewhere. Mark it inactive instead.'); }
  };
  const runAction = (fn) => async (...a) => { try { await fn(api, ...a); } catch (e) { alert(errText(e)); } };
  const show = (v) => (v === true ? 'Yes' : v === false ? 'No' : v);
  const isStatus = (c) => c === 'status';

  return (
    <>
      <PageHeader title={cfg.title}>
        {(cfg.toolbar || []).map((t) => canEdit && <button key={t.label} className="sec" onClick={() => runAction(t.run)(load)}>{t.label}</button>)}
        {canEdit && <button onClick={async () => { setErr(''); await loadLookups(); setForm(blank()); }}>+ Add</button>}
      </PageHeader>
      <div className="card">
        {form && (
          <div className="card flat">
            <div className="grid">
              {cfg.fields.filter((f) => f.name !== 'sales_manager' || form.role === 'SALES').map((f) => (
                <div key={f.name}>
                  <label>{f.label}{f.required && ' *'}</label>
                  {f.type === 'textarea' ? <textarea rows={2} value={form[f.name] ?? ''} onChange={(e) => setForm({ ...form, [f.name]: e.target.value })} />
                    : f.type === 'checkbox' ? <input type="checkbox" checked={!!form[f.name]} onChange={(e) => setForm({ ...form, [f.name]: e.target.checked })} />
                    : (f.options || f.lookup) ? (
                      <select value={form[f.name] ?? ''} onChange={(e) => setForm({ ...form, [f.name]: e.target.value, ...(f.name === 'role' && e.target.value !== 'SALES' ? { sales_manager: '' } : {}) })}>
                        {!f.options && <option value="">-- select --</option>}
                        {f.options ? f.options.map((o) => (typeof o === 'string' ? <option key={o}>{o}</option> : <option key={o.value} value={o.value}>{o.label}</option>))
                          : (lookups[f.name] || []).map((o) => <option key={o.id} value={o.id}>{o[f.lookupLabel]}</option>)}
                      </select>
                    ) : <input type={f.type || 'text'} step="any" required={!!f.required || (f.name === 'password' && !form.id)} value={form[f.name] ?? ''} onChange={(e) => setForm({ ...form, [f.name]: e.target.value })} />}
                </div>
              ))}
            </div>
            <p className="err">{err}</p>
            <button onClick={save}>Save</button> <button className="sec" onClick={() => setForm(null)}>Cancel</button>
          </div>
        )}
        <div className="tablewrap">
          <table>
            <thead><tr>{cfg.columns.map((c) => <th key={c}>{c.replace(/_/g, ' ').replace(/\b\w/g, (m) => m.toUpperCase())}</th>)}<th /></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.id}>
                {cfg.columns.map((c) => <td key={c}>{isStatus(c) ? <Badge v={r[c]} /> : String(show(r[c]) ?? '')}</td>)}
                <td><div className="btns">
                  {(cfg.actions || []).filter((a) => canEdit && a.show(r)).map((a) => <button key={a.label} className={`sm ${a.cls || ''}`} onClick={() => runAction(a.run)(r, load)}>{a.label}</button>)}
                  {canEdit && <>
                    <button className="sm sec" onClick={async () => { setErr(''); await loadLookups(); setForm({ ...r }); }}>Edit</button>
                    <button className="sm del" onClick={() => del(r)}>Delete</button></>}
                </div></td>
              </tr>))}</tbody>
          </table>
        </div>
      </div>
    </>
  );
}
