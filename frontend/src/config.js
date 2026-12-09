// Single source of truth for the backend location.
// VITE_API_URL empty/unset  -> same origin (Vercel serves /api from this project).
// VITE_API_URL=https://...  -> explicit backend origin (local dev, split hosting).
const raw = (import.meta.env.VITE_API_URL || '').trim();
export const API_URL = raw.replace(/\/+$/, '');

export function apiUrl(path) {
  return `${API_URL}${path.startsWith('/') ? path : `/${path}`}`;
}

export async function apiPost(path, body, { token, signal } = {}) {
  const headers = { 'Content-Type': 'application/json' };
  if (token) headers.Authorization = `Bearer ${token}`;
  const res = await fetch(apiUrl(path), {
    method: 'POST', headers, body: JSON.stringify(body || {}), signal,
  });
  let data = null;
  try { data = await res.json(); } catch { data = null; }
  return data || { status: 'error', message: `Unexpected response (${res.status})` };
}
