import React from 'react';
import { motion } from 'framer-motion';
import { BrandLogo } from './Brand';

// Shared two-column layout for the authentication pages (login, unlock, TOTP, recovery):
// left = full logo (LOGO.png) + a short explanation + highlights, right = the page's card.
// Stacks to logo → card → explanation below 900 px. Styles live in index.css (.sv-hero*).

const icon = (d) => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{d}</svg>
);

const AUTH_ICONS = {
  shares: icon(<><circle cx="12" cy="5" r="2.5" /><circle cx="5" cy="18" r="2.5" /><circle cx="19" cy="18" r="2.5" /><path d="M10.8 7.2 6.2 15.8M13.2 7.2l4.6 8.6M7.5 18h9" /></>),
  lock: icon(<><rect x="4" y="11" width="16" height="10" rx="2" /><path d="M8 11V7a4 4 0 0 1 8 0v4" /><circle cx="12" cy="16" r="1.4" /></>),
  recover: icon(<><path d="M3 12a9 9 0 1 0 3-6.7" /><path d="M3 4v5h5" /><path d="M12 8v4l3 2" /></>),
  file: icon(<><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" /><path d="M14 3v5h5" /><path d="M9 14l2 2 4-4" /></>),
  phone: icon(<><rect x="7" y="2" width="10" height="20" rx="2" /><path d="M11 18h2" /></>),
  google: icon(<><circle cx="12" cy="12" r="9" /><path d="M12 12h8" /><path d="M16.5 6.5A6.5 6.5 0 1 0 18 15" /></>),
  drive: icon(<><path d="M8 3h8l5 9-4 7H7l-4-7z" /><path d="M8 3l4 7 4-7M3 12h18" /></>),
};

export default function AuthLayout({ lead, points = [], children, priority = false, heading }) {
  return (
    <div className="sv-hero">
      <motion.div
        className="sv-hero-logo"
        initial={{ opacity: 0, y: -10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ delay: 0.1, duration: 0.45 }}
      >
        {heading && <h1 className="sv-visually-hidden">{heading}</h1>}
        <BrandLogo width={340} priority={priority} className="sv-login-logo" />
      </motion.div>

      <motion.div
        className="sv-hero-copy"
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ delay: 0.25, duration: 0.45 }}
      >
        {lead && <p className="sv-hero-lead" data-tutorial="auth-explanation">{lead}</p>}
        {points.length > 0 && (
          <ul className="sv-hero-points">
            {points.map((pt) => (
              <li key={pt.title}>
                <span className="sv-hero-icon" aria-hidden="true">{AUTH_ICONS[pt.icon] || AUTH_ICONS.lock}</span>
                <span>
                  <strong>{pt.title}</strong>
                  <span>{pt.text}</span>
                </span>
              </li>
            ))}
          </ul>
        )}
      </motion.div>

      <motion.div
        className="sv-hero-auth"
        initial={{ opacity: 0, y: 24 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ delay: 0.12, duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
      >
        {children}
      </motion.div>
    </div>
  );
}

/** Full-height page wrapper for auth flows outside the homepage. */
export function AuthPage({ children }) {
  return <div className="sv-auth-page">{children}</div>;
}
