import React, { useState } from 'react';
import api from '../api';

export default function Login() {
  const [f, setF] = useState({ username: '', password: '' });
  const [err, setErr] = useState('');
  const submit = async (e) => {
    e.preventDefault();
    try {
      const r = await api.post('auth/token/', f);
      localStorage.setItem('token', r.data.access);
      window.location.href = '/';
    } catch { setErr('Invalid username or password'); }
  };
  return (
    <div className="login-wrap">
      <form onSubmit={submit} className="card login-card">
        <div style={{ textAlign: 'center', marginBottom: 10 }}><img src="/aura-logo.png" alt="Aura" style={{ height: 48 }} /><h2 style={{ marginTop: 8 }}>Aura ERP – Login</h2></div>
        <label>Username</label><input value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} autoFocus />
        <label style={{ marginTop: 8 }}>Password</label>
        <input type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
        <p className="err">{err}</p><button style={{ width: '100%' }}>Login</button>
      </form>
    </div>
  );
}
