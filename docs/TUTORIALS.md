# Guided tutorials

The tutorial overlay is a client-side React component with no additional database or analytics
service. It uses page-specific steps and `data-tutorial` markers to highlight controls, dim the
surrounding view, and place a short explanation nearby. Users can open **Help** to replay a guide.

## Coverage

- Home: Shamir 2-of-3, username and master-password requirements, registration, Google Drive,
  unlock, recovery, documentation, verification, MFA, About, and legal pages.
- Registration and share download: Google identity, Drive file, server share, encrypted local
  share, safe storage, and the recovery path.
- Normal unlock and recovery: local-share verification, supported file types, current TOTP code,
  linked Google account, recovery password, replacement-share download, and return to the vault.
- MFA setup: username, identity checks, QR scan, code verification, and enrollment completion.
- Vault and registration views: credential add, view/hide, copy, edit, delete, sign-out, sign-out
  everywhere, and key rotation.
- Key rotation and return: confirmation warning, identity checks, re-encryption, share replacement,
  session revocation, local-share download, and return to the vault.
- Documentation, verification, About, privacy, and terms: short page-specific navigation help.

Recovery and key rotation are described separately. Recovery re-issues the local share and does not
revoke compromised shares. Key rotation replaces shares and re-encrypts vault entries.

## Safety and accessibility

- The component never reads form values or vault records. It only writes
  `shamirsecurity:tutorial:v1:<page-id>` with `completed` or `skipped` to local storage.
- Guides never submit forms, start OAuth, delete credentials, rotate keys, or revoke sessions.
  Sensitive actions remain behind their existing checks and confirmation controls.
- Password display controls are hidden when a tour starts. MFA guidance points to explanatory copy,
  not the QR code, setup key, or one-time-code fields.
- Missing, hidden, and disabled targets fall back to an explanation card that can still be skipped
  or advanced. Brief entrance animations are allowed to finish before a target is marked missing.
- The overlay supports Next, Previous, Skip, Finish, Escape, and left/right arrow keys; focus returns
  to the Help button when the tour closes. Reduced-motion preferences disable tour animations and
  use immediate target scrolling.
- The positioning logic avoids visible errors, security warning panels, and MFA username warnings.

## Tests

`cd frontend && npm test` runs component interaction tests for first-visit behavior, step controls,
skip/replay persistence, keyboard dismissal, stage transitions, missing/disabled/animated targets,
warning placement, non-submission of protected actions, and storage privacy. A coverage test verifies
that every static tutorial selector has a corresponding `data-tutorial` marker.
