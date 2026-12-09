// Vault session handling.
// The browser never holds the golden key: the backend returns a short-lived,
// encrypted vault token. It lives in sessionStorage (this tab only, cleared when
// the tab closes) — never localStorage.

const TOKEN = 'sv_vault_token';
const USER = 'sv_vault_user';
const EXPIRES = 'sv_vault_expires';

// Keys written by the pre-fix frontend. They held the golden key and a recovery
// password in localStorage; purge them on every load.
const LEGACY_KEYS = ['goldenKey', 'recovery_internal_pw', 'recovery_id', 'recovery_user'];

export function purgeLegacyStorage() {
  try { LEGACY_KEYS.forEach((k) => localStorage.removeItem(k)); } catch { /* ignore */ }
}

export function setVaultSession(username, token, expiresInSeconds = 1800) {
  try {
    sessionStorage.setItem(TOKEN, token);
    sessionStorage.setItem(USER, username);
    sessionStorage.setItem(EXPIRES, String(Date.now() + expiresInSeconds * 1000));
    localStorage.setItem('vaultUser', username); // non-secret: pre-fills the username
  } catch { /* ignore */ }
}

export function getVaultSession() {
  try {
    const token = sessionStorage.getItem(TOKEN);
    const username = sessionStorage.getItem(USER);
    const exp = Number(sessionStorage.getItem(EXPIRES) || 0);
    if (!token || !username) return null;
    if (exp && Date.now() > exp) { clearVaultSession(); return null; }
    return { token, username };
  } catch { return null; }
}

export function clearVaultSession() {
  try {
    sessionStorage.removeItem(TOKEN);
    sessionStorage.removeItem(USER);
    sessionStorage.removeItem(EXPIRES);
    localStorage.removeItem('justRegistered');
  } catch { /* ignore */ }
  purgeLegacyStorage();
}

// Random URL-safe nonce binding an OAuth round-trip to this browser tab.
export function newNonce() {
  const bytes = new Uint8Array(32);
  crypto.getRandomValues(bytes);
  return btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

export function savePending(kind, value) {
  try { sessionStorage.setItem(`sv_pending_${kind}`, JSON.stringify(value)); } catch { /* ignore */ }
}
export function loadPending(kind) {
  try { return JSON.parse(sessionStorage.getItem(`sv_pending_${kind}`) || 'null'); } catch { return null; }
}
export function clearPending(kind) {
  try { sessionStorage.removeItem(`sv_pending_${kind}`); } catch { /* ignore */ }
}
