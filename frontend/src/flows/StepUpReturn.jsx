import React, { useEffect, useRef, useState } from 'react';
import { FlowBrand } from '../components/Brand';
import Tutorial from '../components/Tutorial';
import { apiPost } from '../config';
import { loadPending, clearPending, setVaultSession } from '../session';

const STEPUP_ERRORS = {
  GOOGLE_DENIED: 'Google sign-in was cancelled. Nothing was changed.',
  OAUTH_CLIENT_INVALID: "Google sign-in isn't available for this app right now. Nothing was changed. Please try again later.",
  GOOGLE_ACCOUNT_MISMATCH: 'That Google account does not hold this vault\'s share. Nothing was changed.',
  ROTATION_CONFLICT: 'The vault changed during key rotation, so nothing was changed. Please try again.',
  SESSION_EXPIRED: 'The confirmation took too long. Please start again.',
  SESSION_ALREADY_USED: 'This confirmation link was already used.',
  SESSION_NOT_FOUND: 'Session not found. Please start again.',
  MISSING_STATE: 'The sign-in response was incomplete. Please try again.',
  OAUTH_NO_IDENTITY: 'Google did not confirm your identity. Please try again.',
  DRIVE_API_DISABLED: "Google Drive isn't available for this app right now, so nothing was saved. Please try again later or contact support.",
  DRIVE_PERMISSION_MISSING: "Google Drive access wasn't granted. Start again and tick the Google Drive permission on Google's screen.",
  DRIVE_QUOTA_EXCEEDED: "Your Google Drive is full. Free up some space and start again.",
  DRIVE_UNAVAILABLE: "Google Drive didn't respond. Please start again in a moment.",
};

function download(text) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([text], { type: 'application/octet-stream' }));
  a.download = 'local_share.enc';
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

// Return page after the Google step-up for KEY ROTATION (and any step-up error).
export default function StepUpReturn({ params, onOpenVault, onHome }) {
  const error = params.get('stepup_error');
  const stepupId = params.get('stepup_id');
  const [state, setState] = useState(error ? 'error' : 'loading');
  const [message, setMessage] = useState(error ? (STEPUP_ERRORS[error] || 'The confirmation failed. Nothing was changed.') : '');
  const [result, setResult] = useState(null);
  const started = useRef(false);

  useEffect(() => {
    if (error || started.current) return;
    started.current = true;
    const pending = loadPending('stepup');
    clearPending('stepup');
    if (!pending || pending.stepup_id !== stepupId) {
      // One-shot (ref-guarded) consumption of the pending nonce; the error state is final.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setState('error'); setMessage('This link is not valid in this browser tab.'); return;
    }
    apiPost('/api/rotate/result', { stepup_id: stepupId, nonce: pending.nonce })
      .then((data) => {
        if (data.status === 'success') {
          setVaultSession(data.username, data.vault_token, data.expires_in);
          setResult(data);
          download(data.new_local_share);          // the old file no longer works
          setState('done');
        } else { setState('error'); setMessage(data.message || 'Could not finish key rotation.'); }
      })
      .catch(() => { setState('error'); setMessage('Network error. If the rotation finished, use recovery to get a new local share.'); });
  }, [error, stepupId]);

  return (
    <div className="sv-page" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', minHeight: '100vh' }}>
      <div style={{ maxWidth: 460, padding: 28, textAlign: 'center' }}>
        <FlowBrand />
        {state === 'loading' && <p>Finishing key rotation…</p>}
        {state === 'error' && (
          <>
            <div className="sv-alert sv-alert-error">{message}</div>
            <button type="button" className="sv-btn" style={{ marginTop: 16 }} onClick={onHome}>Go to Home</button>
          </>
        )}
        {state === 'done' && result && (
          <>
            <h2 style={{ color: 'var(--gold)' }}>Vault key rotated</h2>
            <p>
              A new <code>local_share.enc</code> was downloaded. Keep it safe; it uses your new password.
              Your old file and all earlier sessions no longer work.
            </p>
            <div style={{ display: 'flex', gap: 10, justifyContent: 'center', marginTop: 16, flexWrap: 'wrap' }}>
              <button type="button" className="sv-btn" data-tutorial="rotation-result-download" onClick={() => download(result.new_local_share)}>Download again</button>
              <button type="button" className="sv-btn" data-tutorial="rotation-result-open" onClick={() => {
                window.dispatchEvent(new CustomEvent('sv:tutorial-finish', { detail: { id: 'rotation-result' } }));
                onOpenVault();
              }}>Open vault</button>
            </div>
            <Tutorial
              id="rotation-result"
              title="After key rotation"
              autoStart={state === 'done'}
              steps={[
                { title: 'Store the replacement share', text: 'The new local_share.enc file is encrypted with your new password. Save it somewhere private and reliable; the tutorial never reads its contents.', target: '[data-tutorial="rotation-result-download"]' },
                { title: 'Old shares are invalid', text: 'Previously issued local and Drive shares no longer work with this vault key. Existing sessions were revoked during rotation.' },
                { title: 'Return to the vault', text: 'Open the vault with the new session. Keep the replacement local share available for your next normal unlock.', target: '[data-tutorial="rotation-result-open"]' },
              ]}
            />
          </>
        )}
      </div>
    </div>
  );
}
