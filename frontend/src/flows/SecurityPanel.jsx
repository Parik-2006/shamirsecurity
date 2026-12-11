import React, { useState } from 'react';
import { apiPost } from '../config';
import { newNonce, savePending } from '../session';
import Tutorial from '../components/Tutorial';

// Vault-side security actions:
//  * Sign out everywhere — every vault session issued so far stops working.
//  * Rotate vault key    — new master key + new shares; every stored entry is
//    re-encrypted and ALL old shares (old local_share.enc, old Drive file) become
//    useless. Needs a fresh authenticator code and a Google confirmation.
export default function SecurityPanel({ vaultToken, onSignedOut }) {
  const [open, setOpen] = useState(false);
  const [code, setCode] = useState('');
  const [pw, setPw] = useState('');
  const [pw2, setPw2] = useState('');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const [confirmedRotation, setConfirmedRotation] = useState(false);

  const signOutEverywhere = async () => {
    setErr(''); setMsg(''); setBusy(true);
    try {
      const data = await apiPost('/api/session/revoke-all', {}, { token: vaultToken });
      if (data.status === 'success') { onSignedOut(); return; }
      setErr(data.message || 'Could not sign out other sessions.');
    } catch { setErr('Network error. Please try again.'); }
    finally { setBusy(false); }
  };

  const startRotation = async () => {
    setErr(''); setMsg('');
    if (!/^\d{6}$/.test(code)) { setErr('Enter the 6-digit authenticator code.'); return; }
    if (pw.length < 8) { setErr('The new password must be at least 8 characters.'); return; }
    if (pw !== pw2) { setErr('The passwords do not match.'); return; }
    if (!confirmedRotation) { setErr('Confirm that you understand the rotation warning.'); return; }
    setBusy(true);
    try {
      const nonce = newNonce();
      const data = await apiPost('/api/rotate/init', { totp_code: code, new_password: pw, nonce }, { token: vaultToken });
      if (data.status === 'redirect' && data.auth_url && data.stepup_id) {
        savePending('stepup', { stepup_id: data.stepup_id, nonce, purpose: 'rotate' });
        setMsg('Redirecting to Google to confirm…');
        window.location.href = data.auth_url;
        return;
      }
      setErr(data.message || 'Key rotation could not start.');
    } catch { setErr('Network error. Please try again.'); }
    finally { setBusy(false); setCode(''); }
  };

  const input = {
    width: '100%', padding: '9px 12px', borderRadius: 8, marginTop: 6,
    background: 'rgba(255,255,255,0.03)', border: '1px solid var(--border-subtle)',
    color: 'var(--text-primary, #eee)', fontFamily: 'inherit',
  };
  const button = {
    padding: '8px 14px', borderRadius: 8, cursor: busy ? 'wait' : 'pointer',
    background: 'transparent', border: '1px solid rgba(255,215,80,0.3)', color: 'var(--gold)',
    fontWeight: 600, fontSize: '0.8rem',
  };

  return (
    <section style={{
      marginTop: 24, padding: 20, borderRadius: 12,
      border: '1px solid var(--border-subtle)', background: 'rgba(255,255,255,0.02)',
    }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }}>
        <h3 style={{ margin: 0, fontSize: '0.95rem', color: 'var(--gold)' }}>Security</h3>
        <Tutorial
          id="vault-key-rotation"
          title="Master-key rotation"
          autoStart={open}
          steps={[
            { title: 'When to rotate', text: 'Rotation is useful if the master password, local share or Google account may have been exposed.', target: '[data-tutorial="vault-rotate-key"]' },
            { title: 'Verify your identity', text: 'Rotation requires a current authenticator code, a new local-share password and Google confirmation before it can proceed.', target: '[data-tutorial="rotation-warning"]' },
            { title: 'Existing entries are re-encrypted', text: 'The server re-encrypts every stored credential under the replacement vault key. Concurrent changes are checked before the rotation completes.' },
            { title: 'Old shares stop working', text: 'All existing shares are replaced. After rotation, previously issued local and Drive shares cannot unlock the new vault key.' },
            { title: 'Confirm before continuing', text: 'Acknowledge the warning only after you are ready to securely store the new local share. Rotation also revokes active sessions.', target: '[data-tutorial="rotation-confirm"]' },
            { title: 'Complete the protected flow', text: 'The Rotate key button starts the verified Google step-up. The result page provides a replacement local share to download.', target: '[data-tutorial="rotation-submit"]' },
          ]}
        />
      </div>
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', marginTop: 12 }}>
        <button type="button" data-tutorial="vault-sign-out-everywhere" style={button} disabled={busy} onClick={signOutEverywhere}>Sign out everywhere</button>
        <button type="button" data-tutorial="vault-rotate-key" style={button} disabled={busy} onClick={() => { setOpen(o => !o); setConfirmedRotation(false); }}>
          {open ? 'Cancel key rotation' : 'Rotate vault key…'}
        </button>
      </div>

      {open && (
        <div style={{ marginTop: 16, maxWidth: 420, fontSize: '0.82rem', color: 'var(--text-muted)' }}>
          <p style={{ marginTop: 0 }}>
            Use this if your password, your <code>local_share.enc</code> file or your Google account may have been
            exposed. You will confirm with Google, then download a <strong>new</strong> local share protected by the
            new password. Your old file stops working. Passwords that were already exposed should still be changed
            at the services themselves.
          </p>
          <div data-tutorial="rotation-warning" className="sv-alert sv-alert-warning" style={{ marginBottom: 12 }}>
            Rotation replaces all shares and invalidates existing vault sessions. Download and securely store the replacement local share when the flow completes.
          </div>
          <label>Authenticator code
            <input style={input} inputMode="numeric" maxLength={6} value={code}
                   onChange={e => setCode(e.target.value.replace(/\D/g, ''))} />
          </label>
          <label style={{ display: 'block', marginTop: 10 }}>New password
            <input style={input} type="password" autoComplete="new-password" value={pw} onChange={e => setPw(e.target.value)} />
          </label>
          <label style={{ display: 'block', marginTop: 10 }}>Confirm new password
            <input style={input} type="password" autoComplete="new-password" value={pw2} onChange={e => setPw2(e.target.value)} />
          </label>
          <label data-tutorial="rotation-confirm" style={{ display: 'flex', alignItems: 'flex-start', gap: 8, marginTop: 14, color: 'var(--text-secondary)', lineHeight: 1.45 }}>
            <input type="checkbox" checked={confirmedRotation} onChange={e => setConfirmedRotation(e.target.checked)} />
            I understand that old shares stop working and I must securely store the new local share.
          </label>
          <button type="button" data-tutorial="rotation-submit" style={{ ...button, marginTop: 14 }} disabled={busy || !confirmedRotation} onClick={startRotation}>
            {busy ? 'Working…' : 'Rotate key'}
          </button>
        </div>
      )}
      {msg && <div className="sv-alert" style={{ marginTop: 12 }}>{msg}</div>}
      {err && <div className="sv-alert sv-alert-error" style={{ marginTop: 12 }}>{err}</div>}
    </section>
  );
}
