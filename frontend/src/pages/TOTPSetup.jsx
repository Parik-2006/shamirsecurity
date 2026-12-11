import React, { useState, useEffect, useRef } from 'react';
import AuthLayout, { AuthPage } from '../components/AuthLayout';
import Tutorial from '../components/Tutorial';
import { motion, AnimatePresence } from 'framer-motion';
import { QRCodeSVG } from 'qrcode.react';

import { apiPost } from '../config';
import { newNonce, savePending, loadPending, clearPending } from '../session';

// ─── Icons ────────────────────────────────────────────────────────────────────
const QRIcon = () => (
  <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/>
    <rect x="3" y="14" width="7" height="7"/>
    <path d="M14 14h.01M14 17h.01M17 14h.01M17 17h3M20 14v3"/>
  </svg>
);
const CheckIcon = () => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
    <polyline points="20 6 9 17 4 12"/>
  </svg>
);
const PhoneIcon = () => (
  <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <rect x="5" y="2" width="14" height="20" rx="2" ry="2"/><line x1="12" y1="18" x2="12.01" y2="18"/>
  </svg>
);
const ShieldIcon = () => (
  <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>
  </svg>
);
const CopyIcon = () => (
  <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>
  </svg>
);

// ─── QR Code via qrcode.react (Reliable Client-side Gen) ───────────────────────
function QRCodeDisplay({ uri }) {
  return (
    <motion.div
      className="sv-mfa-qr-box"
      initial={{ opacity: 0, scale: 0.9 }}
      animate={{ opacity: 1, scale: 1 }}
      transition={{ duration: 0.4 }}
      style={{
        width: 'clamp(202px, 30dvh, 208px)', height: 'clamp(202px, 30dvh, 208px)', margin: '0 auto clamp(10px, 1.5dvh, 18px)',
        padding: 9,
        borderRadius: 16, overflow: 'hidden',
        border: '1.5px solid rgba(90,210,190,0.3)',
        boxShadow: '0 0 32px rgba(90,210,190,0.15)',
        background: '#fff',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center'
      }}
    >
      {uri ? (
        <QRCodeSVG 
          value={uri} 
          size={180}
          level="H"
          includeMargin={false}
          imageSettings={{
            src: "/favicon.ico",
            x: undefined,
            y: undefined,
            height: 24,
            width: 24,
            excavate: true,
          }}
        />
      ) : (
        <div style={{ color: '#666', fontSize: 12 }}>Generating QR...</div>
      )}
    </motion.div>
  );
}

// ─── TOTP Digit Input (Robust Implementation) ────────────────────────────────
export function TOTPInput({ value, onChange, onSubmit, loading }) {
  const refs = React.useRef([]);
  
  // Ensure value is always exactly 6 chars (padded with spaces if needed)
  const code = (value || '').padEnd(6, ' ');
  const digits = code.split('').slice(0, 6);

  // Focus the first box once, on mount of the verify step, if nothing is typed yet.
  // Deliberately mount-only: refocusing on every keystroke would fight the user.
  const initiallyEmpty = React.useRef(value === '');
  React.useEffect(() => {
    if (initiallyEmpty.current) refs.current[0]?.focus();
  }, []);

  const handleChange = (idx, e) => {
    const char = e.target.value.slice(-1); // Take only the last character entered
    if (!/^[0-9]$/.test(char) && char !== '') return;
    
    const newCodeArr = code.split('');
    newCodeArr[idx] = char || ' ';
    const newVal = newCodeArr.join('');
    onChange(newVal.trimEnd());

    // Auto focus next
    if (char && idx < 5) {
      refs.current[idx + 1]?.focus();
    }
  };

  const handleKeyDown = (idx, e) => {
    if (e.key === 'Backspace') {
      if (!digits[idx] || digits[idx] === ' ') {
        if (idx > 0) {
          refs.current[idx - 1]?.focus();
          const newCodeArr = code.split('');
          newCodeArr[idx - 1] = ' ';
          onChange(newCodeArr.join('').trimEnd());
        }
      } else {
        const newCodeArr = code.split('');
        newCodeArr[idx] = ' ';
        onChange(newCodeArr.join('').trimEnd());
      }
    } else if (e.key === 'ArrowLeft' && idx > 0) {
      refs.current[idx - 1]?.focus();
    } else if (e.key === 'ArrowRight' && idx < 5) {
      refs.current[idx + 1]?.focus();
    } else if (e.key === 'Enter' && value.length === 6) {
      onSubmit?.();
    }
  };

  const handlePaste = (e) => {
    e.preventDefault();
    const data = e.clipboardData.getData('text').replace(/[^0-9]/g, '').slice(0, 6);
    if (data) {
      onChange(data);
      refs.current[Math.min(data.length, 5)]?.focus();
    }
  };

  return (
    <div className="sv-otp" role="group" aria-label="6-digit authenticator code" onPaste={handlePaste}>
      {digits.map((digit, i) => (
        <input
          key={i}
          ref={el => refs.current[i] = el}
          type="text"
          inputMode="numeric"
          pattern="[0-9]*"
          maxLength={1}
          value={digit === ' ' ? '' : digit}
          onChange={e => handleChange(i, e)}
          onKeyDown={e => handleKeyDown(i, e)}
          onFocus={e => e.target.select()}
          disabled={loading}
          className="sv-otp-box"
          aria-label={`Digit ${i + 1}`}
          style={{
            background: 'rgba(13,16,20,0.9)',
            border: `1.5px solid ${digit !== ' ' ? 'rgba(90,210,190,0.7)' : 'rgba(90,210,190,0.18)'}`,
            borderRadius: 12, color: '#5ad2be',
            transition: 'all 0.2s cubic-bezier(0.4, 0, 0.2, 1)',
            boxShadow: digit !== ' ' ? '0 0 12px rgba(90,210,190,0.1)' : 'none',
          }}
        />
      ))}
    </div>
  );
}

// ─── Main TOTP Setup Component ──────────────────────────────────────────────
export default function TOTPSetup({ onBack, onComplete, sessionToken, initialStep, loggedUserName, stepupId, backLabel = 'Back to Login' }) {
  // share-verified token: from the unlock flow, or re-issued after the Google step-up
  const [token,          setToken]          = useState(sessionToken || '');
  const [step,           setStep]           = useState(initialStep || 'enter-username'); // enter-username | setup | verify | done
  const [username,       setUsername]       = useState('');
  const [totpSecret,     setTotpSecret]     = useState('');
  const [provisioningUri, setProvisioningUri] = useState('');
  const [totpCode,       setTotpCode]       = useState('');
  const [loading,        setLoading]        = useState(false);
  const [error,          setError]          = useState('');
  const [copied,         setCopied]         = useState(false);
  
  useEffect(() => {
    const savedUser = localStorage.getItem('vaultUser');
    if (savedUser) setUsername(savedUser);
  }, []);

  // Back from the Google step-up: collect the new secret (one-time, bound to this tab).
  const stepupStarted = useRef(false);
  useEffect(() => {
    if (!stepupId || stepupStarted.current) return;
    stepupStarted.current = true;             // run once (StrictMode double-invokes effects)
    const pending = loadPending('stepup');
    clearPending('stepup');
    if (!pending || pending.stepup_id !== stepupId) {
      setError('This setup link is not valid in this browser tab. Please start again.');
      return;
    }
    setLoading(true);
    apiPost('/api/totp/setup/complete', { stepup_id: stepupId, nonce: pending.nonce })
      .then((data) => {
        if (data.status === 'success') {
          setToken(data.session_token);
          if (data.username) setUsername(data.username);
          setTotpSecret(data.secret);
          setProvisioningUri(data.provisioning_uri);
          setStep('setup');
        } else {
          setError(data.message || 'Authenticator setup failed. Please start again.');
        }
      })
      .catch(() => setError('Network error. Please try again.'))
      .finally(() => setLoading(false));
  }, [stepupId]);

  const handleSetup = async () => {
    if (!token) {
      setError('For security, unlock with your password and local share first, then choose "Need to setup QR code?".');
      return;
    }
    
    // Validation: Ensure the username matches the session
    if (loggedUserName && username.trim().toLowerCase() !== loggedUserName.trim().toLowerCase()) {
      setError(`Username must match the one you logged in with: "${loggedUserName}"`);
      return;
    }

    setError(''); setLoading(true);
    try {
      const nonce = newNonce();
      const data = await apiPost('/api/totp/setup', { session_token: token, nonce });
      if (data.status === 'redirect' && data.auth_url && data.stepup_id) {
        // Enrolling an authenticator needs a Google confirmation (the account holding share 1).
        savePending('stepup', { stepup_id: data.stepup_id, nonce, purpose: 'totp' });
        window.location.href = data.auth_url;
        return;
      }
      if (data.status === 'success') {
        setTotpSecret(data.secret);
        setProvisioningUri(data.provisioning_uri);
        setStep('setup');
      } else {
        setError(data.message || 'TOTP setup failed.');
      }
    } catch { setError('Network error. Please try again.'); }
    finally { setLoading(false); }
  };

  const handleVerify = async () => {
    if (totpCode.length !== 6) { setError('Please enter the 6-digit code.'); return; }
    setError('');    setLoading(true);
    try {
      if (!token) { setError('Session missing. Please unlock again.'); return; }
      const data = await apiPost('/api/unlock/complete', { session_token: token, totp_code: totpCode });
      if (data.status === 'success') {
        window.dispatchEvent(new CustomEvent('sv:tutorial-finish', { detail: { id: 'mfa-setup' } }));
        if (onComplete) onComplete(data);
        else setStep('done');
      } else {
        setError(data.message || 'Invalid code. Please try again.');
        setTotpCode('');
      }
    } catch { setError('Network error. Please try again.'); }
    finally { setLoading(false); }
  };

  const copySecret = () => {
    navigator.clipboard.writeText(totpSecret).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    });
  };

  return (
    <motion.div
      initial={{ opacity: 0, scale: 0.99 }}
      animate={{ opacity: 1, scale: 1 }}
      exit={{ opacity: 0, scale: 1.01 }}
      transition={{ duration: 0.3 }}
      className="sv-mfa-page"
    >
      <AuthPage>
        <div className="sv-mfa-wrap">
          <AuthLayout
            heading="MFA Protection"
            lead="Add a time-based authenticator check to your vault. Your code changes every 30 seconds and helps protect access if a password is exposed."
            points={[
              { icon: 'phone', title: 'Authenticator app', text: 'Use a trusted app to scan the setup code and generate sign-in codes.' },
              { icon: 'lock', title: 'Identity checks stay in place', text: 'Setup still requires your vault session and Google confirmation when requested.' },
            ]}
          >
            <div className="sv-mfa-toolbar">
              <button type="button" onClick={onBack} className="sv-btn sv-btn-ghost sv-auth-back">{backLabel}</button>
              <Tutorial
                id="mfa-setup"
                title="Authenticator setup"
                autoStart={!new URLSearchParams(window.location.search).has('stepup_id')}
                steps={[
                  { title: 'Use your vault username', text: 'Enter the same username used for this vault. Setup still checks your unlocked session, password verification and Google identity when required.', target: '[data-tutorial="mfa-username"]' },
                  { title: 'Start protected setup', text: 'This button requests authenticator setup. If prompted, confirm the Google account that holds your Drive share.', target: '[data-tutorial="mfa-start"]' },
                  { title: 'Scan the setup code', text: 'Scan the QR code in your authenticator app, or enter its setup key manually. Keep the setup key private.', target: '[data-tutorial="mfa-qr-guidance"]' },
                  { title: 'Continue to verification', text: 'After scanning the setup code, choose Confirm Setup to move to code verification.', target: '[data-tutorial="mfa-confirm"]' },
                  { title: 'Enter the current code', text: 'Use the current six-digit code from the app. The code changes regularly; the tour does not read or retain it.', target: '[data-tutorial="mfa-code-guidance"]' },
                  { title: 'Verify enrollment', text: 'Submit the code to enable MFA. Invalid, expired or replayed codes are rejected by existing server checks.', target: '[data-tutorial="mfa-verify"]' },
                  { title: 'Setup complete', text: 'After successful verification, your authenticator is linked. You will need its current code when unlocking the vault.' },
                ]}
              />
            </div>

            <div className="sv-card sv-auth-card sv-mfa-card">
              <div className="sv-auth-card-accent" style={{ background: 'linear-gradient(90deg, transparent, rgba(90,210,190,0.5), transparent)' }} />
              <div className="sv-auth-title">
                <span className="sv-mfa-shield" aria-hidden="true"><ShieldIcon /></span>
                <span><h2>MFA Protection</h2><p>Authenticator enrollment | RFC 6238</p></span>
              </div>

              <AnimatePresence mode="wait">
                {step === 'enter-username' && (
                  <motion.div key="username" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -12 }}>
                    <p style={{ color: 'var(--text-secondary)', fontSize: 13, marginBottom: 14, lineHeight: 1.6 }}>
                      Add an extra layer of security to your vault with an authenticator app.
                    </p>
                    <div className="sv-mfa-warning">
                      <p>IMPORTANT: Enter the exact same username you used for your vault.</p>
                    </div>
                    <div style={{ marginBottom: 16 }}>
                      <label className="sv-label" htmlFor="mfa-username">Username</label>
                      <input
                        id="mfa-username"
                        data-tutorial="mfa-username"
                        className="sv-input"
                        type="text"
                        placeholder="your_username"
                        value={username}
                        onChange={e => setUsername(e.target.value)}
                        onKeyDown={e => e.key === 'Enter' && handleSetup()}
                        autoComplete="username"
                      />
                    </div>
                    <motion.button
                      whileHover={{ scale: 1.02 }} whileTap={{ scale: 0.98 }}
                      className="sv-btn sv-btn-primary sv-btn-full"
                      data-tutorial="mfa-start"
                      onClick={handleSetup}
                      disabled={loading}
                      style={{ background: 'linear-gradient(135deg, #5ad2be, #26a89a)', borderColor: '#5ad2be' }}
                    >
                      {loading ? <span className="sv-spinner" style={{ borderTopColor: '#0d0f12' }} /> : <QRIcon />}
                      {loading ? 'Generating secret...' : 'Setup Authenticator'}
                    </motion.button>
                  </motion.div>
                )}

                {step === 'setup' && (
                  <motion.div key="setup" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -12 }}>
                    <p data-tutorial="mfa-qr-guidance" style={{ color: 'var(--text-secondary)', fontSize: 13, marginBottom: 12, textAlign: 'center', lineHeight: 1.55 }}>
                      Scan this QR code with your authenticator app. Keep the setup key private.
                    </p>
                    {provisioningUri && <QRCodeDisplay uri={provisioningUri} />}
                    <div style={{ textAlign: 'center', marginBottom: 14 }}>
                      <p style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 7 }}>Or enter this code manually:</p>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8, justifyContent: 'center', flexWrap: 'wrap' }}>
                        <code style={{ background: 'rgba(13,16,20,0.9)', padding: '6px 12px', borderRadius: 6, border: '1px solid rgba(255,215,80,0.2)', fontSize: 12, color: 'var(--gold)', letterSpacing: '0.15em', fontFamily: 'monospace' }}>{totpSecret}</code>
                        <button type="button" onClick={copySecret} aria-label="Copy authenticator setup key" style={{ background: 'transparent', border: '1px solid rgba(255,215,80,0.2)', borderRadius: 6, padding: '6px 10px', cursor: 'pointer', color: copied ? 'var(--success)' : 'var(--text-muted)', transition: 'all 0.2s' }}>
                          {copied ? <CheckIcon /> : <CopyIcon />}
                        </button>
                      </div>
                    </div>
                    <motion.button
                      whileHover={{ scale: 1.02 }} whileTap={{ scale: 0.98 }}
                      className="sv-btn sv-btn-primary sv-btn-full"
                      data-tutorial="mfa-confirm"
                      onClick={() => { setStep('verify'); setTotpCode(''); }}
                      style={{ background: 'linear-gradient(135deg, #5ad2be, #26a89a)', borderColor: '#5ad2be' }}
                    >
                      <PhoneIcon /> Confirm Setup
                    </motion.button>
                  </motion.div>
                )}

                {step === 'verify' && (
                  <motion.div key="verify" initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -12 }}>
                    <div style={{ textAlign: 'center', marginBottom: 16 }}>
                      <div style={{ color: '#5ad2be', display: 'flex', justifyContent: 'center', marginBottom: 8 }}><PhoneIcon /></div>
                      <p data-tutorial="mfa-code-guidance" style={{ color: 'var(--text-secondary)', fontSize: 13, marginBottom: 3 }}>Enter the 6-digit code from your app.</p>
                      <p style={{ color: 'var(--text-muted)', fontSize: 11 }}>Code refreshes every 30 seconds</p>
                    </div>
                    <div style={{ marginBottom: 18 }}>
                      <TOTPInput value={totpCode} onChange={setTotpCode} onSubmit={handleVerify} loading={loading} />
                    </div>
                    <motion.button
                      whileHover={{ scale: 1.02 }} whileTap={{ scale: 0.98 }}
                      className="sv-btn sv-btn-primary sv-btn-full"
                      data-tutorial="mfa-verify"
                      onClick={handleVerify}
                      disabled={loading || totpCode.length < 6}
                      style={{ background: 'linear-gradient(135deg, #5ad2be, #26a89a)', borderColor: '#5ad2be' }}
                    >
                      {loading ? <span className="sv-spinner" style={{ borderTopColor: '#0d0f12' }} /> : null}
                      {loading ? 'Verifying...' : 'Verify & Enable'}
                    </motion.button>
                    <button type="button" onClick={() => setStep('setup')} className="sv-mfa-back-qr">Back to QR code</button>
                  </motion.div>
                )}

                {step === 'done' && (
                  <motion.div key="done" initial={{ opacity: 0, scale: 0.98 }} animate={{ opacity: 1, scale: 1 }} style={{ textAlign: 'center', padding: '8px 0' }}>
                    <div className="sv-mfa-done-icon"><CheckIcon /></div>
                    <h3 style={{ color: 'var(--success)', fontFamily: 'var(--font-display)', fontSize: 21, marginBottom: 7 }}>MFA Active!</h3>
                    <p style={{ color: 'var(--text-secondary)', fontSize: 13, lineHeight: 1.6, marginBottom: 18 }}>
                      Multi-Factor Authentication is now linked to your vault. You will need your authenticator app every time you unlock.
                    </p>
                    <button type="button" className="sv-btn sv-btn-primary sv-btn-full" onClick={onBack}>Return to Home</button>
                  </motion.div>
                )}
              </AnimatePresence>

              <AnimatePresence>
                {error && (
                  <motion.div
                    initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }} exit={{ opacity: 0, height: 0 }}
                    className="sv-alert sv-alert-error"
                    style={{ marginTop: 14 }}
                    role="alert"
                  >
                    <span aria-hidden="true">!</span><span>{error}</span>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>
          </AuthLayout>
        </div>
      </AuthPage>
    </motion.div>
  );
}
