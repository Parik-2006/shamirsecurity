import React, { useEffect } from 'react';
import { Link, useLocation } from 'react-router-dom';
import './legal.css';

// One place for the public identity used by both legal pages and the footer.
export const APP_NAME = 'ShamirSecurity';
export const PRODUCT_NAME = 'Shamir Vault';
export const CONTACT_EMAIL = 'parikshithbb.cs25@rvce.edu.in';
export const LAST_UPDATED = '10 December 2026';

function Lock() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="var(--gold)" strokeWidth="2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <rect x="3" y="11" width="18" height="11" rx="2" ry="2" />
      <path d="M7 11V7a5 5 0 0 1 10 0v4" />
    </svg>
  );
}

export function Mail() {
  return <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>;
}

export default function LegalLayout({ title, children }) {
  const { pathname, hash } = useLocation();

  useEffect(() => {
    const prev = document.title;
    document.title = `${title} · ${APP_NAME}`;
    return () => { document.title = prev; };
  }, [title]);

  useEffect(() => {
    const target = hash ? document.getElementById(hash.slice(1)) : null;
    if (target) target.scrollIntoView();
    else window.scrollTo(0, 0);
  }, [pathname, hash]);

  return (
    <div className="legal-page">
      <header className="legal-topbar">
        <Link to="/" className="legal-brand">
          <span className="legal-brand-mark"><Lock /></span>
          {APP_NAME}
        </Link>
        <nav className="legal-nav" aria-label="Legal">
          <Link to="/" >Home</Link>
          <Link to="/privacy" aria-current={pathname === '/privacy' ? 'page' : undefined}>Privacy Policy</Link>
          <Link to="/terms" aria-current={pathname === '/terms' ? 'page' : undefined}>Terms of Service</Link>
        </nav>
      </header>

      <main className="legal-card">
        <h1>{title}</h1>
        <p className="legal-meta">{APP_NAME} ({PRODUCT_NAME}) · Last updated {LAST_UPDATED}</p>
        {children}
      </main>

      <footer className="legal-footer">
        © {new Date().getFullYear()} {APP_NAME} · <Link to="/privacy">Privacy</Link> · <Link to="/terms">Terms</Link> · <Mail />
      </footer>
    </div>
  );
}
