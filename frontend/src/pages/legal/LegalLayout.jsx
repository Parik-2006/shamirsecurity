import React, { useEffect } from 'react';
import { Link, useLocation } from 'react-router-dom';
import './legal.css';
import { BrandMark } from '../../components/Brand';
import Tutorial from '../../components/Tutorial';

// One place for the public identity used by both legal pages and the footer.
export const APP_NAME = 'ShamirSecurity';
export const PRODUCT_NAME = 'Shamir Vault';
export const CONTACT_EMAIL = 'parikshithbb.cs25@rvce.edu.in';
export const LAST_UPDATED = '10 December 2026';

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
          <BrandMark size={34} />
          {APP_NAME}
        </Link>
        <nav className="legal-nav" aria-label="Legal">
          <Link to="/" data-tutorial="legal-home">Home</Link>
          <Link to="/privacy" aria-current={pathname === '/privacy' ? 'page' : undefined}>Privacy Policy</Link>
          <Link to="/terms" aria-current={pathname === '/terms' ? 'page' : undefined}>Terms of Service</Link>
          <Tutorial
            id={`legal-${title.toLowerCase().replace(/\s+/g, '-')}`}
            title={`${title} guide`}
            steps={title === 'Privacy Policy' ? [
              { title: 'Privacy overview', text: 'Start with the summary, then review the sections on data processing, Google Drive access, retention and security.', target: '[data-tutorial="legal-summary"]' },
              { title: 'Navigate the policy', text: 'Use the contents list to jump directly to a topic. The page updates the URL fragment for the selected section.', target: '[data-tutorial="legal-toc"]' },
              { title: 'Return to ShamirSecurity', text: 'Use Home to return to the vault application.', target: '[data-tutorial="legal-home"]' },
            ] : [
              { title: 'Terms summary', text: 'The summary covers the service, your security responsibilities and the key material you need to retain.', target: '[data-tutorial="legal-summary"]' },
              { title: 'Review the service terms', text: 'The sections below explain eligibility, account responsibilities and service limits.', target: '[data-tutorial="terms-service"]' },
              { title: 'Return to ShamirSecurity', text: 'Use Home to return to the vault application.', target: '[data-tutorial="legal-home"]' },
            ]}
          />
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
