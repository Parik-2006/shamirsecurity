import React, { useState, useEffect } from 'react';
import { createPortal } from 'react-dom';
import { apiPost } from '../config';

// Edit / delete controls for one vault entry. The server scopes every change to the
// signed-in vault (token) and to entry rows only; this component only collects input.

const ERRORS = {
  ENTRY_CHANGED: 'This entry changed meanwhile (for example a key rotation). The vault was reloaded; please try again.',
  ENTRY_NOT_FOUND: 'This entry no longer exists. The vault was reloaded.',
  KEY_MISMATCH: 'This entry was encrypted with a different key and cannot be changed in this session.',
  SESSION_REVOKED: 'This session was signed out. Please unlock again.',
  SESSION_EXPIRED: 'Your vault session expired. Please unlock again.',
  SESSION_INVALID: 'Your vault session expired. Please unlock again.',
  RATE_LIMITED: 'Too many changes in a short time. Please wait a few minutes.',
};
const errorText = (d) => ERRORS[d?.code] || d?.message || 'The change failed. Nothing was saved.';

const PencilIcon = () => (
  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M12 20h9" /><path d="M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4Z" />
  </svg>
);
const TrashIcon = () => (
  <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M3 6h18" /><path d="M8 6V4h8v2" /><path d="M19 6l-1 14H6L5 6" />
  </svg>
);

const iconBtn = (danger) => ({
  display: 'inline-flex', alignItems: 'center', justifyContent: 'center',
  width: 30, height: 30, borderRadius: 7, cursor: 'pointer',
  background: 'rgba(255,255,255,0.03)',
  border: `1px solid ${danger ? 'rgba(255,99,99,0.25)' : 'var(--border-subtle)'}`,
  color: danger ? '#ff7b7b' : 'var(--text-secondary)',
});

function Modal({ title, onClose, children }) {
  useEffect(() => {
    const onKey = (e) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  // Portal: table rows are animated (transformed) and the card clips overflow.
  return createPortal(
    <div role="dialog" aria-modal="true" aria-label={title}
      onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}
      style={{
        position: 'fixed', inset: 0, zIndex: 1000, background: 'rgba(0,0,0,0.6)',
        display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16,
      }}>
      <div className="sv-card" style={{ width: '100%', maxWidth: 420, padding: '26px 24px', textAlign: 'left' }}>
        <h3 style={{ fontFamily: 'var(--font-display)', fontSize: '1.1rem', fontWeight: 800, margin: '0 0 16px' }}>{title}</h3>
        {children}
      </div>
    </div>,
    document.body,
  );
}

export default function EntryActions({ entry, vaultToken, onChanged }) {
  const [mode, setMode] = useState(null);           // null | 'edit' | 'delete'
  const [service, setService] = useState('');
  const [user, setUser] = useState('');
  const [pass, setPass] = useState('');
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  if (entry.id == null) return null;                 // older API without ids: read-only

  const open = (m) => {
    setService(entry.service || ''); setUser(entry.username || ''); setPass(entry.password || '');
    setShow(false); setError(''); setMode(m);
  };
  const close = () => { if (!busy) { setMode(null); setPass(''); } };

  const run = async (path, payload) => {
    setBusy(true); setError('');
    try {
      const d = await apiPost(path, payload, { token: vaultToken });
      if (d.status === 'success') { setMode(null); setPass(''); onChanged?.(); return; }
      setError(errorText(d));
      if (d.code === 'ENTRY_CHANGED' || d.code === 'ENTRY_NOT_FOUND') onChanged?.();
    } catch {
      setError('Network error. Nothing was saved.');
    } finally {
      setBusy(false);
    }
  };

  const save = (e) => {
    e.preventDefault();
    if (!service.trim() || !pass) { setError('Service and password are required.'); return; }
    run('/api/update_password', { id: entry.id, service_name: service, service_username: user, password_to_save: pass });
  };

  return (
    <>
      <div style={{ display: 'flex', gap: 6, justifyContent: 'flex-end' }}>
        <button type="button" data-tutorial="vault-edit-entry" style={iconBtn(false)} onClick={() => open('edit')}
          title={`Edit ${entry.service}`} aria-label={`Edit ${entry.service}`}><PencilIcon /></button>
        <button type="button" data-tutorial="vault-delete-entry" style={iconBtn(true)} onClick={() => open('delete')}
          title={`Delete ${entry.service}`} aria-label={`Delete ${entry.service}`}><TrashIcon /></button>
      </div>

      {mode === 'edit' && (
        <Modal title="Edit entry" onClose={close}>
          <form onSubmit={save}>
            <label className="sv-label" htmlFor={`svc-${entry.id}`}>Service</label>
            <input id={`svc-${entry.id}`} className="sv-input" value={service} maxLength={256}
              onChange={(e) => setService(e.target.value)} autoFocus />
            <label className="sv-label" htmlFor={`usr-${entry.id}`} style={{ marginTop: 12, display: 'block' }}>Username</label>
            <input id={`usr-${entry.id}`} className="sv-input" value={user} maxLength={256} autoComplete="off"
              onChange={(e) => setUser(e.target.value)} />
            <label className="sv-label" htmlFor={`pw-${entry.id}`} style={{ marginTop: 12, display: 'block' }}>Password</label>
            <div style={{ display: 'flex', gap: 8 }}>
              <input id={`pw-${entry.id}`} className="sv-input" type={show ? 'text' : 'password'} value={pass}
                autoComplete="new-password" onChange={(e) => setPass(e.target.value)} style={{ flex: 1 }} />
              <button type="button" className="sv-btn sv-btn-ghost" onClick={() => setShow((s) => !s)}
                style={{ padding: '0 12px', fontSize: '0.75rem' }}>{show ? 'Hide' : 'Show'}</button>
            </div>
            {error && <div className="sv-alert sv-alert-error" style={{ marginTop: 14 }}>{error}</div>}
            <div style={{ display: 'flex', gap: 10, marginTop: 18, justifyContent: 'flex-end' }}>
              <button type="button" className="sv-btn sv-btn-ghost" onClick={close} disabled={busy}>Cancel</button>
              <button type="submit" className="sv-btn sv-btn-primary" disabled={busy}>{busy ? 'Saving…' : 'Save'}</button>
            </div>
          </form>
        </Modal>
      )}

      {mode === 'delete' && (
        <Modal title="Delete entry?" onClose={close}>
          <p style={{ color: 'var(--text-secondary)', fontSize: '0.9rem', lineHeight: 1.6, margin: 0 }}>
            <strong style={{ color: 'var(--text-primary)' }}>{entry.service}</strong>
            {entry.username ? <> ({entry.username})</> : null} will be removed from your vault. This cannot be undone.
          </p>
          {error && <div className="sv-alert sv-alert-error" style={{ marginTop: 14 }}>{error}</div>}
          <div style={{ display: 'flex', gap: 10, marginTop: 18, justifyContent: 'flex-end' }}>
            <button type="button" className="sv-btn sv-btn-ghost" onClick={close} disabled={busy}>Cancel</button>
            <button type="button" className="sv-btn sv-btn-danger" disabled={busy}
              onClick={() => run('/api/delete_password', { id: entry.id })}>{busy ? 'Deleting…' : 'Delete'}</button>
          </div>
        </Modal>
      )}
    </>
  );
}
