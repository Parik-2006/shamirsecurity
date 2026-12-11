import React, { useState, useRef } from 'react';
import AuthLayout, { AuthPage } from '../components/AuthLayout';
import Tutorial from '../components/Tutorial';
import { motion, AnimatePresence } from 'framer-motion';
import { TOTPInput } from '../pages/TOTPSetup';

import { apiPost } from '../config';

const ArrowLeftIcon = () => (
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M19 12H5"/><path d="M12 19l-7-7 7-7"/>
  </svg>
);

const UploadIcon = () => (
  <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
    <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
    <polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/>
  </svg>
);

const ShieldKeyIcon = () => (
  <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>
  </svg>
);

const CheckIcon = () => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
    <polyline points="20 6 9 17 4 12"/>
  </svg>
);

const UPLOAD_COPY = {
  lead: 'Unlocking needs two of your three shares: the local_share.enc file you saved at registration '
    + 'and the share held on our server. Your password decrypts the file during unlock.',
  points: [
    { icon: 'file', title: 'Your local share', text: 'Upload local_share.enc. It is decrypted with your password and checked against your account.' },
    { icon: 'shares', title: 'Two of three shares', text: 'The file and the server share rebuild the vault key; either one alone reveals nothing.' },
    { icon: 'phone', title: 'Then your authenticator', text: 'After the file is verified, a 6-digit authenticator code completes the unlock.' },
  ],
};
const TOTP_COPY = {
  lead: 'Your share file is verified. The second factor is a time-based code from your authenticator app: '
    + 'the vault opens only when both are correct.',
  points: [
    { icon: 'phone', title: '6-digit code, renewed every 30 s', text: 'Open Google Authenticator (or another TOTP app) and enter the current ShamirSecurity code.' },
    { icon: 'google', title: 'No authenticator yet?', text: 'Use the QR setup link. You confirm with Google first, then still verify a code from the app.' },
    { icon: 'recover', title: 'Lost your authenticator?', text: 'There is no self-service reset: Google sign-in alone never opens the vault, and Recovery also needs this code.' },
  ],
};

const MAX_SHARE_BYTES = 64 * 1024;

export default function NormalUnlockFlow({ username, password, onUnlock, onBack, onGoToSetupMFA, initialStep = 0, initialSessionToken = '' }) {
  const [step, setStep] = useState(initialStep); // 0: upload, 1: totp
  const [localShare, setLocalShare] = useState(null);
  const [fileName, setFileName] = useState('');
  const [dragOver, setDragOver] = useState(false);
  const [sessionToken, setSessionToken] = useState(initialSessionToken);
  const [totpCode, setTotpCode] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [info, setInfo] = useState('');
  const fileInputRef = useRef(null);

  const [fileError, setFileError] = useState('');
  const [shareRejected, setShareRejected] = useState(false);
  const readFile = (file) => {
    if (!file) return;
    setError(''); setFileError(''); setShareRejected(false);
    if (file.size === 0 || file.size > MAX_SHARE_BYTES) {
      setLocalShare(null); setFileName(file.name);
      setFileError(file.size === 0 ? 'This file is empty.' : 'This file is too large to be a share file.');
      return;
    }
    const reader = new FileReader();
    reader.onload = (evt) => {
      const text = evt.target.result.trim();
      setFileName(file.name);
      if (!text) { setLocalShare(null); setFileError('This file is empty.'); return; }
      setLocalShare(text);
    };
    reader.onerror = () => { setLocalShare(null); setFileError('The file could not be read.'); };
    reader.readAsText(file);
  };

  const handleVerifyShare = async () => {
    setError(''); setShareRejected(false); setLoading(true);
    try {
      if (!localShare) { setError('Please upload your local_share.enc file.'); return; }
      const data = await apiPost('/api/unlock/verify-share', { username, password, local_share: localShare });
      if (data.status === 'success') {
        setSessionToken(data.session_token);
        setStep(1);
        setInfo(!data.totp_enrolled
          ? 'Share verified ✓ — No authenticator is enrolled yet: use "Need to setup QR code?" below (you will confirm with Google).'
          : data.totp_legacy
            ? 'Share verified ✓ — Security update: please re-enrol your authenticator with "Need to setup QR code?" below (your old QR code may have been exposed; you will confirm with Google).'
            : 'Share verified ✓ — Enter your Google Authenticator code.');
      } else {
        // Only a server rejection of the file/password marks the file as not accepted;
        // rate limits and network problems are shown as plain errors.
        setShareRejected(data.code === 'UNLOCK_FAILED');
        setError(data.message || 'Share verification failed.');
      }
    } catch { setError('Network error. Please try again.'); }
    finally { setLoading(false); }
  };

  const handleUnlockComplete = async () => {
    if (totpCode.length !== 6) { setError('Please enter all 6 digits.'); return; }
    setError(''); setLoading(true);
    try {
      const data = await apiPost('/api/unlock/complete', { session_token: sessionToken, totp_code: totpCode });
      if (data.status === 'success' && data.vault_token) {
        window.dispatchEvent(new CustomEvent('sv:tutorial-finish', { detail: { id: 'normal-unlock' } }));
        onUnlock(data.vault_token, data.username || username, data.expires_in);
      } else {
        setError(data.message || 'TOTP verification failed.');
      }
    } catch { setError('Network error. Please try again.'); }
    finally { setLoading(false); }
  };

  const copy = step === 0 ? UPLOAD_COPY : TOTP_COPY;
  const zoneState = dragOver ? 'drag' : fileError ? 'invalid' : localShare ? (shareRejected ? 'invalid' : 'selected') : 'idle';

  return (
    <AuthPage>
      <AuthLayout heading="Unlock your vault" lead={copy.lead} points={copy.points}>
        <div className="sv-flow-tools">
          <button className="sv-btn sv-btn-ghost sv-auth-back" onClick={step === 0 ? onBack : () => { setStep(0); setTotpCode(''); setError(''); }}>
            <ArrowLeftIcon /> {step === 0 ? 'Back to login' : 'Back'}
          </button>
          <Tutorial
            id="normal-unlock"
            title={step === 0 ? 'Local share verification' : 'Authenticator verification'}
            autoStart={step === 0}
            steps={step === 0 ? [
              { title: 'Choose your local share', text: 'Select or drag the local_share.enc file you downloaded. The app accepts .enc and .txt files up to 64 KB. File contents are not saved by the tutorial.', target: '[data-tutorial="unlock-file"]' },
              { title: 'Verify the share', text: 'The server checks the encrypted share with your username and master password before proceeding. A single share alone cannot rebuild your vault key.', target: '[data-tutorial="unlock-verify"]' },
              { title: 'Continue with MFA', text: 'After the share is verified, enter the current six-digit code from your authenticator app to complete unlock.' },
            ] : [
              { title: 'Open your authenticator', text: 'Use the authenticator app linked to this vault and enter its current six-digit code. The code refreshes about every 30 seconds.', target: '[data-tutorial="unlock-code-guidance"]' },
              { title: 'Unlock the vault', text: 'The vault opens after the server accepts the current code. Invalid, expired and replayed codes remain rejected.', target: '[data-tutorial="unlock-complete"]' },
              { title: 'Authenticator setup', text: 'If this vault needs authenticator setup, use the setup link. Google confirmation and the existing identity checks still apply.', target: '[data-tutorial="unlock-mfa-setup"]' },
            ]}
          />
        </div>

        <div className="sv-card sv-auth-card">
          <div className="sv-auth-card-accent" style={{ background: 'linear-gradient(90deg, transparent, rgba(255,215,80,0.5), transparent)' }} />

          <div className="sv-auth-title">
            <div style={{ color: 'var(--gold)', display: 'flex' }}><ShieldKeyIcon /></div>
            <div>
              <h2>Unlock Vault</h2>
              <p>{step === 0 ? 'Step 1 of 2 · local share file' : 'Step 2 of 2 · authenticator code'}</p>
            </div>
          </div>

          <AnimatePresence mode="wait">
            {step === 0 ? (
              <motion.div key="upload" initial={{ opacity: 0, x: -20 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: 20 }}>
                <div
                  className="sv-dropzone"
                  data-tutorial="unlock-file"
                  data-state={zoneState}
                  role="button"
                  tabIndex={0}
                  aria-label="Choose your local_share.enc file"
                  aria-describedby="sv-drop-status"
                  onClick={() => fileInputRef.current?.click()}
                  onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fileInputRef.current?.click(); } }}
                  onDragOver={e => { e.preventDefault(); setDragOver(true); }}
                  onDragLeave={() => setDragOver(false)}
                  onDrop={e => { e.preventDefault(); setDragOver(false); readFile(e.dataTransfer.files[0]); }}
                >
                  <input ref={fileInputRef} type="file" accept=".enc,.txt" onChange={e => { readFile(e.target.files[0]); e.target.value = ''; }} style={{ display: 'none' }} />
                  <div style={{ color: zoneState === 'invalid' ? 'var(--danger)' : localShare ? 'var(--success)' : 'var(--text-muted)', marginBottom: 8, display: 'flex', justifyContent: 'center' }}>
                    {localShare && zoneState === 'selected' ? <CheckIcon /> : <UploadIcon />}
                  </div>
                  <div id="sv-drop-status" aria-live="polite">
                    {fileError ? (
                      <>
                        <div style={{ color: 'var(--danger)', fontSize: 13, fontWeight: 600 }}>{fileError}</div>
                        <div style={{ color: 'var(--text-muted)', fontSize: 12 }}>{fileName} · choose another file</div>
                      </>
                    ) : localShare ? (
                      <>
                        <div style={{ color: zoneState === 'invalid' ? 'var(--danger)' : 'var(--success)', fontSize: 13, fontWeight: 600 }}>
                          {zoneState === 'invalid' ? 'Not accepted — check the file and password' : 'File selected ✓'}
                        </div>
                        <div style={{ color: 'var(--text-muted)', fontSize: 12, overflowWrap: 'anywhere' }}>{fileName} · click to change</div>
                      </>
                    ) : (
                      <>
                        <div style={{ color: 'var(--text-secondary)', fontSize: 14 }}>Drop your file here, or <span style={{ color: 'var(--gold)' }}>browse</span></div>
                        <div style={{ color: 'var(--text-muted)', fontSize: 12 }}>.enc or .txt · local_share.enc</div>
                      </>
                    )}
                  </div>
                </div>
                <button className="sv-btn sv-btn-primary sv-btn-full" data-tutorial="unlock-verify" onClick={handleVerifyShare} disabled={loading || !localShare} aria-busy={loading}>
                  {loading ? <><span className="sv-spinner" /> Verifying…</> : 'Verify Share'}
                </button>
              </motion.div>
            ) : (
              <motion.div key="totp" initial={{ opacity: 0, x: 20 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -20 }}>
                {info && <div className="sv-alert sv-alert-success" style={{ marginBottom: 14, fontSize: 12.5 }}>{info}</div>}

                <p data-tutorial="unlock-code-guidance" style={{ color: 'var(--text-secondary)', fontSize: 14, margin: '0 0 12px', textAlign: 'center' }}>
                  Enter your <span style={{ color: 'var(--gold)', fontWeight: 700 }}>Google Authenticator</span> code
                </p>
                <div style={{ marginBottom: 16 }}>
                  <TOTPInput value={totpCode} onChange={setTotpCode} onSubmit={handleUnlockComplete} loading={loading} />
                </div>

                <button className="sv-btn sv-btn-primary sv-btn-full" data-tutorial="unlock-complete" onClick={handleUnlockComplete} disabled={loading || totpCode.length < 6} aria-busy={loading}>
                  {loading ? <><span className="sv-spinner" /> Unlocking…</> : 'Unlock Vault'}
                </button>

                <button
                  data-tutorial="unlock-mfa-setup"
                  onClick={() => onGoToSetupMFA(sessionToken)}
                  style={{ width: '100%', marginTop: 12, background: 'none', border: 'none', color: 'var(--gold)', fontSize: 12, cursor: 'pointer', textDecoration: 'underline', padding: 4 }}
                >
                  Need to setup QR code? Click here
                </button>
                <p style={{ margin: '6px 0 0', fontSize: 11, color: 'var(--text-muted)', textAlign: 'center', lineHeight: 1.5 }}>
                  Requires the Google Authenticator app (iOS/Android) or another TOTP app.
                </p>
              </motion.div>
            )}
          </AnimatePresence>

          {error && <div className="sv-alert sv-alert-error" role="alert" style={{ marginTop: 14 }}>{error}</div>}
        </div>
      </AuthLayout>
    </AuthPage>
  );
}
