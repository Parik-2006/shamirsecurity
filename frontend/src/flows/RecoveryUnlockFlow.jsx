import React, { useState, useEffect } from 'react';
import AuthLayout, { AuthPage } from '../components/AuthLayout';
import Tutorial from '../components/Tutorial';
import { motion, AnimatePresence } from 'framer-motion';
import { TOTPInput } from '../pages/TOTPSetup';

import { apiPost } from '../config';
import { newNonce, savePending, loadPending, clearPending } from '../session';

const ArrowLeftIcon = () => (
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M19 12H5"/><path d="M12 19l-7-7 7-7"/>
  </svg>
);

const GoogleIcon = () => (
  <svg width="20" height="20" viewBox="0 0 48 48">
    <path fill="#FFC107" d="M43.6 20.1H42V20H24v8h11.3C33.6 32.7 29.3 35 24 35c-6.1 0-11-4.9-11-11s4.9-11 11-11c2.8 0 5.3 1 7.2 2.7l5.7-5.7C33.6 7.1 29 5 24 5 12.9 5 4 13.9 4 25s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.7-.4-4z"/>
    <path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.6 16.1 19 13 24 13c2.8 0 5.3 1 7.2 2.7l5.7-5.7C33.6 7.1 29 5 24 5 16.3 5 9.6 9.1 6.3 14.7z"/>
    <path fill="#4CAF50" d="M24 45c5 0 9.5-1.9 12.9-5l-6-5.2C29.3 36.3 26.8 37 24 37c-5.2 0-9.6-3.2-11.3-7.8l-6.5 5C9.6 41 16.3 45 24 45z"/>
    <path fill="#1976D2" d="M43.6 20.1H42V20H24v8h11.3c-.8 2.3-2.3 4.2-4.3 5.6l.1-.1 6 5.2C37 39.5 44 34 44 25c0-1.3-.1-2.7-.4-4z"/>
  </svg>
);

const DownloadIcon = () => (
  <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
    <polyline points="7 10 12 15 17 10"/>
    <line x1="12" y1="15" x2="12" y2="3"/>
  </svg>
);

const UploadCloudIcon = () => (
  <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
    <polyline points="16 16 12 12 8 16"/>
    <line x1="12" y1="12" x2="12" y2="21"/>
    <path d="M20.39 18.39A5 5 0 0 0 18 9h-1.26A8 8 0 1 0 3 16.3"/>
  </svg>
);

const ShieldIcon = () => (
  <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>
  </svg>
);

const STEP_LABELS = ['Authenticate', 'Code + Password', 'Download Share', 'Open Vault'];

function StepBar({ step }) {
  return (
    <ol className="sv-steps" aria-label="Recovery progress">
      {STEP_LABELS.map((label, i) => {
        const done   = step > i;
        const active = step === i;
        const color  = done ? '#3ecf8e' : active ? '#5ad2be' : 'rgba(255,255,255,0.28)';
        return (
          <li
            key={label}
            className="sv-step"
            aria-current={active ? 'step' : undefined}
            style={{
              '--c': color,
              '--bg': done ? 'rgba(62,207,142,0.15)' : active ? 'rgba(90,210,190,0.12)' : 'transparent',
              '--line': step >= i ? '#3ecf8e' : 'rgba(255,255,255,0.1)',
            }}
          >
            <span className="sv-step-dot" aria-hidden="true">{done ? '✓' : i + 1}</span>
            <span className="sv-step-label">
              {label}<span className="sv-visually-hidden">{done ? ' (done)' : active ? ' (current)' : ''}</span>
            </span>
          </li>
        );
      })}
    </ol>
  );
}

const RECOVERY_COPY = {
  lead: 'Lost your local_share.enc file? Recovery rebuilds your vault key from the other two shares, '
    + 'the copy in your Google Drive and the one on our server, and gives you a new share file.',
  points: [
    { icon: 'google', title: 'Confirm with Google', text: 'Sign in with the Google account that created the vault, so its Drive share can be read.' },
    { icon: 'phone', title: 'Authenticator code still required', text: 'Google sign-in alone never opens the vault: your 6-digit TOTP code must also be correct.' },
    { icon: 'file', title: 'Download a new share file', text: 'Protect it with a new password. Your old file, if found, keeps working with its old password.' },
  ],
};

const RECOVERY_ERRORS = {
  GOOGLE_DENIED: 'Google sign-in was cancelled.',
  MISSING_STATE: 'The sign-in response was incomplete. Please start again.',
  SESSION_NOT_FOUND: 'Recovery session not found. Please start again.',
  SESSION_ALREADY_USED: 'This recovery link was already used. Please start again.',
  SESSION_EXPIRED: 'Recovery session expired. Please start again.',
  GOOGLE_ACCOUNT_MISMATCH: 'That Google account is not the one linked to this vault.',
  SHARE1_NOT_FOUND: 'No recovery share was found in that Google Drive. Sign in with the account you used when creating the vault.',
  OAUTH_NO_IDENTITY: 'Google did not confirm your identity. Please try again.',
  RECOVERY_FAILED: 'Recovery failed. Please try again.',
  OAUTH_CLIENT_INVALID: "Google sign-in isn't available for this app right now. Nothing was changed. Please try again later.",
  DRIVE_API_DISABLED: "Google Drive isn't available for this app right now, so nothing was saved. Please try again later or contact support.",
  DRIVE_PERMISSION_MISSING: "Google Drive access wasn't granted. Start again and tick the Google Drive permission on Google's screen.",
  DRIVE_QUOTA_EXCEEDED: "Your Google Drive is full. Free up some space and start again.",
  DRIVE_UNAVAILABLE: "Google Drive didn't respond. Please start again in a moment.",
};

export default function RecoveryUnlockFlow({ username: propUsername, onUnlock, onBack }) {
  const [step,         setStep]         = useState(0);
  const [inputUser,    setInputUser]    = useState(propUsername || '');
  const [recoveryId,   setRecoveryId]   = useState('');
  const [recoveryUser, setRecoveryUser] = useState('');
  const [totpCode,     setTotpCode]     = useState('');
  const [tempShare,    setTempShare]    = useState('');
  const [newPw,        setNewPw]        = useState('');
  const [newPw2,       setNewPw2]       = useState('');
  const [vaultToken,   setVaultToken]   = useState('');
  const [expiresIn,    setExpiresIn]    = useState(1800);
  const [downloaded,   setDownloaded]   = useState(false);
  const [loading,      setLoading]      = useState(false);
  const [error,        setError]        = useState('');

  // Detect OAuth redirect back with recovery params
  useEffect(() => {
    const p      = new URLSearchParams(window.location.search);
    const rTotp  = p.get('recovery_totp');
    const rId    = p.get('recovery_id');
    const rError = p.get('recovery_error');

    if (rError) {
      setError(RECOVERY_ERRORS[rError] || 'Recovery failed. Please try again.');
      clearPending('recovery');
      window.history.replaceState({}, '', window.location.pathname);
      return;
    }

    if (rTotp === '1' && rId) {
      const pending = loadPending('recovery');
      if (!pending || pending.recovery_id !== rId) {
        setError('This recovery was started in another tab or browser. Please start again here.');
      } else {
        setRecoveryId(rId);
        setRecoveryUser(pending.username || '');
        setStep(1);
      }
      window.history.replaceState({}, '', window.location.pathname);
    }
  }, []);

  // STEP 0: Kick off Google OAuth
  const handleInit = async () => {
    const user = inputUser.trim();
    if (!user) { setError('Please enter your username.'); return; }
    setError(''); setLoading(true);
    try {
      const nonce = newNonce();
      const data = await apiPost('/api/recovery/init', { username: user, nonce });
      if (data.status === 'redirect' && data.auth_url) {
        // Binds the Google round-trip to this tab (sessionStorage, not localStorage).
        savePending('recovery', { recovery_id: data.recovery_id, username: user, nonce });
        window.location.href = data.auth_url;
      } else {
        setError(data.message || 'Could not start recovery. Please try again.');
      }
    } catch {
      setError('Network error. Please check your connection.');
    } finally {
      setLoading(false);
    }
  };

  // STEP 1: TOTP + a password the user chooses → backend re-derives share3 from
  // share1 (Drive) + share2 (server) and returns it encrypted under that password.
  // Nothing is rotated: the old local file keeps working and recovery is repeatable.
  const handleTOTP = async () => {
    const code = totpCode.replace(/\s/g, '');
    if (code.length !== 6) { setError('Enter all 6 digits.'); return; }
    if (newPw.length < 8) { setError('Choose a password of at least 8 characters for your new share file.'); return; }
    if (newPw !== newPw2) { setError('The two passwords do not match.'); return; }
    const pending = loadPending('recovery');
    if (!pending || pending.recovery_id !== recoveryId) { setError('Recovery session lost. Please start again.'); return; }
    setError(''); setLoading(true);
    try {
      const data = await apiPost('/api/recovery/complete', {
        recovery_id:  recoveryId,
        nonce:        pending.nonce,
        totp_code:    code,
        new_password: newPw,
      });
      if (data.status === 'success') {
        setTempShare(data.new_local_share);
        setVaultToken(data.vault_token);
        setExpiresIn(data.expires_in || 1800);
        setNewPw(''); setNewPw2('');
        clearPending('recovery');
        setStep(2);
      } else {
        setError(data.message || 'Invalid code. Please try again.');
        setTotpCode('');
      }
    } catch {
      setError('Network error. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  // STEP 2: Download the temp share file
  const handleDownload = () => {
    const blob = new Blob([tempShare], { type: 'text/plain' });
    const url  = URL.createObjectURL(blob);
    const a    = document.createElement('a');
    a.href = url;
    a.download = `${recoveryUser || 'vault'}_local_share.enc`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    setDownloaded(true);
  };

  // STEP 3: open the vault with the session the backend already issued (TOTP was verified).
  const handleOpenVault = () => {
    if (!vaultToken) { setError('Session missing. Please start recovery again.'); return; }
    window.dispatchEvent(new CustomEvent('sv:tutorial-finish', { detail: { id: 'recovery-flow' } }));
    onUnlock(vaultToken, recoveryUser, expiresIn);
  };

  return (
    <AuthPage>
      <AuthLayout heading="Recover your vault" lead={RECOVERY_COPY.lead} points={RECOVERY_COPY.points}>
        <div className="sv-flow-tools">
        {/* Back — only on steps 0 and 1; a placeholder keeps the card in place afterwards */}
        {step <= 1 ? (
          <button
            className="sv-btn sv-btn-ghost sv-auth-back"
            onClick={step === 0 ? onBack : () => { setStep(0); setTotpCode(''); setError(''); }}
          >
            <ArrowLeftIcon />
            {step === 0 ? 'Back to login' : 'Cancel recovery'}
          </button>
        ) : (
          <div className="sv-auth-back" aria-hidden="true" style={{ visibility: 'hidden' }}>&nbsp;</div>
        )}
        <Tutorial
          id="recovery-flow"
          title={step === 0 ? 'Recovery · Google account' : step === 1 ? 'Recovery · code and password' : 'Recovery · new local share'}
          autoStart={step === 0 && !new URLSearchParams(window.location.search).has('recovery_totp')}
          steps={step === 0 ? [
            { title: 'Enter the vault username', text: 'Use the username for the vault you are recovering. The tutorial does not read or save it.', target: '[data-tutorial="recovery-username"]' },
            { title: 'Use its linked Google account', text: 'Continue to Google and choose the same account used to create the vault. Recovery retrieves that account’s Drive share; Google sign-in alone does not unlock the vault.', target: '[data-tutorial="recovery-google"]' },
            { title: 'Recovery replaces the local file', text: 'A valid authenticator code is also required. Recovery recreates an encrypted local share; it does not revoke or replace compromised shares.' },
          ] : step === 1 ? [
            { title: 'Confirm the authenticator code', text: 'Enter the current six-digit code from the authenticator linked to this vault. It refreshes about every 30 seconds.', target: '[data-tutorial="recovery-code-guidance"]' },
            { title: 'Choose a new file password', text: 'Choose and confirm a password of at least eight characters. This password protects the replacement local share file.', target: '[data-tutorial="recovery-password-guidance"]' },
            { title: 'Reconstruct the vault', text: 'Submit the current code and the new file password to create a replacement local share. This does not rotate the master key or revoke old shares.', target: '[data-tutorial="recovery-submit"]' },
          ] : [
            { title: 'Download the replacement file', text: 'Download and securely store the new local_share.enc file. It is encrypted with the password you just chose.', target: '[data-tutorial="recovery-download"]' },
            { title: 'Return to the vault', text: 'After saving the new local share, choose Open My Vault to continue with this recovered session.', target: '[data-tutorial="recovery-open-vault"]' },
          ]}
        />
        </div>

        <div className="sv-card sv-auth-card" style={{ border: '1px solid rgba(90,210,190,0.15)' }}>
          <div className="sv-auth-card-accent" style={{ background: 'linear-gradient(90deg, transparent, rgba(90,210,190,0.55), transparent)' }} />

          <div className="sv-auth-title">
            <div style={{
              width: 40, height: 40, borderRadius: 12, flexShrink: 0,
              background: 'rgba(90,210,190,0.1)', border: '1px solid rgba(90,210,190,0.3)',
              display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#5ad2be',
            }}>
              <ShieldIcon />
            </div>
            <div>
              <h2>Recover Your Vault</h2>
              <p>Google sign-in + authenticator code</p>
            </div>
          </div>

          <StepBar step={step} />

          <AnimatePresence mode="wait">

            {/* ── STEP 0: Username + Google OAuth ─────────────────── */}
            {step === 0 && (
              <motion.div key="s0"
                initial={{ opacity: 0, x: -12 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: 12 }}
                transition={{ duration: 0.25 }}
              >
                <div data-tutorial="recovery-google-note" style={{
                  padding: '12px 14px', marginBottom: 16,
                  background: 'rgba(90,210,190,0.05)', border: '1px solid rgba(90,210,190,0.18)',
                  borderRadius: 10, fontSize: 13, color: 'var(--text-secondary)', lineHeight: 1.6,
                }}>
                  Sign in with the <strong style={{ color: '#5ad2be' }}>same Google account</strong> used to create this vault.
                  Your Share 1 will be fetched from Google Drive automatically.
                </div>

                <div style={{ marginBottom: 16 }}>
                  <label className="sv-label" htmlFor="sv-recovery-user">Username</label>
                  <input
                    id="sv-recovery-user"
                    data-tutorial="recovery-username"
                    className="sv-input"
                    type="text"
                    autoComplete="username"
                    placeholder="your_username"
                    value={inputUser}
                    onChange={e => setInputUser(e.target.value)}
                    onKeyDown={e => e.key === 'Enter' && handleInit()}
                    autoFocus
                  />
                </div>

                <button
                  data-tutorial="recovery-google"
                  onClick={handleInit}
                  disabled={loading || !inputUser.trim()}
                  style={{
                    width: '100%', height: 48,
                    display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 12,
                    background: 'rgba(90,210,190,0.1)', border: '1.5px solid rgba(90,210,190,0.4)',
                    borderRadius: 12, cursor: (loading || !inputUser.trim()) ? 'not-allowed' : 'pointer',
                    color: '#5ad2be', fontFamily: 'var(--font-display)', fontSize: 15, fontWeight: 700,
                    opacity: (loading || !inputUser.trim()) ? 0.55 : 1, transition: 'all 0.2s',
                  }}
                >
                  {loading
                    ? <span className="sv-spinner" style={{ borderTopColor: '#5ad2be', width: 18, height: 18 }} />
                    : <GoogleIcon />
                  }
                  {loading ? 'Redirecting to Google…' : 'Continue with Google'}
                </button>
              </motion.div>
            )}

            {/* ── STEP 1: TOTP + new share-file password ───────────── */}
            {step === 1 && (
              <motion.div key="s1"
                initial={{ opacity: 0, x: 12 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -12 }}
                transition={{ duration: 0.25 }}
              >
                {/* Google verified badge */}
                <div style={{
                  display: 'flex', alignItems: 'center', gap: 10, marginBottom: 14,
                  padding: '8px 12px',
                  background: 'rgba(62,207,142,0.07)', border: '1px solid rgba(62,207,142,0.2)',
                  borderRadius: 10,
                }}>
                  <span style={{ color: '#3ecf8e', fontSize: 18, lineHeight: 1 }}>✓</span>
                  <div>
                    <div style={{ fontSize: 12, fontWeight: 700, color: '#3ecf8e' }}>Google identity verified</div>
                    <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 2 }}>
                      Recovering vault for&nbsp;
                      <strong style={{ color: 'var(--text-secondary)' }}>{recoveryUser}</strong>
                    </div>
                  </div>
                </div>

                <div style={{ textAlign: 'center', marginBottom: 12 }}>
                  <p data-tutorial="recovery-code-guidance" style={{ color: 'var(--text-secondary)', fontSize: 14, margin: '0 0 4px' }}>
                    Enter your <span style={{ color: 'var(--gold)', fontWeight: 700 }}>Google Authenticator</span> code
                  </p>
                  <p style={{ color: 'var(--text-muted)', fontSize: 11, margin: 0 }}>
                    6-digit code · refreshes every 30 seconds
                  </p>
                </div>

                <div style={{ marginBottom: 16 }}>
                  <TOTPInput
                    value={totpCode}
                    onChange={setTotpCode}
                    onSubmit={handleTOTP}
                    loading={loading}
                  />
                </div>

                <p data-tutorial="recovery-password-guidance" style={{ color: 'var(--text-secondary)', fontSize: 13, margin: '0 0 8px' }}>
                  Choose a password for your new <strong style={{ color: 'var(--gold)' }}>local_share.enc</strong>
                </p>
                <input
                  type="password" autoComplete="new-password" placeholder="New password (min 8 characters)" aria-label="New share-file password"
                  value={newPw} onChange={e => setNewPw(e.target.value)}
                  className="sv-input" style={{ width: '100%', marginBottom: 10 }}
                />
                <input
                  type="password" autoComplete="new-password" placeholder="Confirm password" aria-label="Confirm share-file password"
                  value={newPw2} onChange={e => setNewPw2(e.target.value)}
                  className="sv-input" style={{ width: '100%', marginBottom: 16 }}
                />

                <button
                  data-tutorial="recovery-submit"
                  onClick={handleTOTP}
                  disabled={loading || totpCode.replace(/\s/g, '').length < 6}
                  style={{
                    width: '100%', height: 48,
                    display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 10,
                    background: totpCode.replace(/\s/g, '').length === 6
                      ? 'linear-gradient(135deg, #5ad2be, #26a89a)'
                      : 'rgba(90,210,190,0.08)',
                    border: 'none', borderRadius: 12,
                    cursor: (loading || totpCode.replace(/\s/g, '').length < 6) ? 'not-allowed' : 'pointer',
                    color: totpCode.replace(/\s/g, '').length === 6 ? '#0d0f12' : 'rgba(90,210,190,0.3)',
                    fontFamily: 'var(--font-display)', fontSize: 15, fontWeight: 700,
                    opacity: loading ? 0.7 : 1, transition: 'all 0.25s',
                    boxShadow: totpCode.replace(/\s/g, '').length === 6
                      ? '0 4px 20px rgba(90,210,190,0.25)' : 'none',
                  }}
                >
                  {loading && <span className="sv-spinner" style={{ borderTopColor: '#0d0f12', width: 18, height: 18 }} />}
                  {loading ? 'Verifying…' : 'Verify & Reconstruct Vault'}
                </button>
              </motion.div>
            )}

            {/* ── STEP 2: Download temp share ──────────────────────── */}
            {step === 2 && (
              <motion.div key="s2"
                initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} exit={{ opacity: 0, scale: 0.96 }}
                transition={{ duration: 0.3 }}
                style={{ textAlign: 'center' }}
              >
                <motion.div
                  animate={{ scale: [1, 1.06, 1] }}
                  transition={{ duration: 2, repeat: Infinity, ease: 'easeInOut' }}
                  style={{
                    width: 60, height: 60, borderRadius: '50%',
                    background: 'rgba(90,210,190,0.12)', border: '2px solid rgba(90,210,190,0.5)',
                    display: 'flex', alignItems: 'center', justifyContent: 'center',
                    margin: '0 auto 12px', color: '#5ad2be',
                  }}
                >
                  <DownloadIcon />
                </motion.div>

                <h3 style={{ fontFamily: 'var(--font-display)', fontSize: 20, color: '#5ad2be', margin: '0 0 10px' }}>
                  Vault Reconstructed!
                </h3>
                <p style={{ color: 'var(--text-secondary)', fontSize: 13, lineHeight: 1.6, marginBottom: 18 }}>
                  Download your new <strong style={{ color: 'var(--gold)' }}>local_share.enc</strong>.
                  <br />Use it with the password you just chose for future unlocks.
                  <br /><span style={{ color: 'var(--text-muted)', fontSize: 12 }}>Your previous share file (if you still have it) keeps working with its old password.</span>
                </p>

                <button
                  data-tutorial="recovery-download"
                  onClick={handleDownload}
                  style={{
                    width: '100%', padding: '14px 20px', marginBottom: 12,
                    display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 12,
                    background: downloaded ? 'rgba(62,207,142,0.1)' : 'rgba(90,210,190,0.1)',
                    border: `1.5px solid ${downloaded ? 'rgba(62,207,142,0.5)' : 'rgba(90,210,190,0.45)'}`,
                    borderRadius: 14, cursor: 'pointer',
                    color: downloaded ? '#3ecf8e' : '#5ad2be',
                    fontFamily: 'var(--font-display)', fontSize: 15, fontWeight: 700,
                    transition: 'all 0.2s',
                  }}
                >
                  {downloaded ? '✓' : <DownloadIcon />}
                  {downloaded
                    ? 'Downloaded ✓ — click to download again'
                    : `Download ${recoveryUser || 'vault'}_local_share.enc`
                  }
                </button>

                <AnimatePresence>
                  {downloaded && (
                    <motion.button
                      data-tutorial="recovery-open-vault"
                      key="next"
                      initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
                      onClick={handleOpenVault}
                      style={{
                        width: '100%', height: 48,
                        display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 10,
                        background: 'var(--gold)', border: 'none', borderRadius: 12,
                        cursor: 'pointer', color: '#0d0f12',
                        fontFamily: 'var(--font-display)', fontSize: 15, fontWeight: 700,
                        boxShadow: '0 4px 20px rgba(255,215,80,0.3)',
                      }}
                    >
                      Open My Vault →
                    </motion.button>
                  )}
                </AnimatePresence>
              </motion.div>
            )}

          </AnimatePresence>

          {/* Error */}
          <AnimatePresence>
            {error && (
              <motion.div
                initial={{ opacity: 0, height: 0 }}
                animate={{ opacity: 1, height: 'auto' }}
                exit={{ opacity: 0, height: 0 }}
                transition={{ duration: 0.2 }}
                className="sv-alert sv-alert-error"
                role="alert"
                style={{ marginTop: 14 }}
              >
                <span>⚠</span><span>{error}</span>
              </motion.div>
            )}
          </AnimatePresence>
        </div>

        <div className="sv-auth-note">Shamir 2-of-3 · Share reconstruction · TOTP verified</div>
      </AuthLayout>
    </AuthPage>
  );
}
