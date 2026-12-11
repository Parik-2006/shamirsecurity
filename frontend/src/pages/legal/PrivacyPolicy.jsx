import React from 'react';
import { Link } from 'react-router-dom';
import LegalLayout, { APP_NAME, PRODUCT_NAME, Mail } from './LegalLayout';

const USER_DATA_POLICY = 'https://developers.google.com/terms/api-services-user-data-policy';

const SECTIONS = [
  ['overview', 'Who we are and what this covers'],
  ['how', 'How the vault works'],
  ['collect', 'Information we process'],
  ['google', 'Google user data'],
  ['use', 'How we use information'],
  ['share', 'Service providers and sharing'],
  ['retention', 'Data retention'],
  ['deletion', 'Deleting your data and account'],
  ['security', 'Security and its limits'],
  ['browser', 'Browser storage and cookies'],
  ['rights', 'Your choices and rights'],
  ['children', 'Children'],
  ['changes', 'Changes to this policy'],
  ['contact', 'Contact'],
];

export default function PrivacyPolicy() {
  return (
    <LegalLayout title="Privacy Policy">
      <div className="legal-summary" data-tutorial="legal-summary">
        <strong>In short:</strong> {APP_NAME} splits your vault's master key into three shares. One share is
        saved as a single file in <strong>your own Google Drive</strong>, one is held in our database, and one is
        a password-protected file you keep on your device. We use Google sign-in to confirm who you are and
        Drive access only to create and read that one share file. We don't see your other Drive files, we don't
        sell data, we don't show ads and we don't use analytics or tracking.
      </div>

      <nav className="legal-toc" aria-label="Contents" data-tutorial="legal-toc">
        <strong>Contents</strong>
        <ol>
          {SECTIONS.map(([id, label]) => <li key={id}><a href={`#${id}`}>{label}</a></li>)}
        </ol>
      </nav>

      <h2 id="overview">1. Who we are and what this covers</h2>
      <p>
        {APP_NAME} (the app is also shown as “{PRODUCT_NAME}”) is a free, independently developed password
        vault. In this policy “we”, “us” and “our” mean the {APP_NAME} project and its developer. This policy
        explains what information the website and its backend process, why, where it is stored, how long it is
        kept and how you can delete it. It applies to this website and its <code>/api</code> backend.
      </p>

      <h2 id="how">2. How the vault works</h2>
      <p>
        When you create a vault, the server generates a random master key and splits it with
        <strong> Shamir Secret Sharing</strong> into three shares. Any <strong>two</strong> shares rebuild the
        key; any single share on its own reveals nothing about it.
      </p>
      <div className="legal-table-wrap">
        <table>
          <thead>
            <tr><th>Share</th><th>Where it is kept</th><th>Who controls it</th></tr>
          </thead>
          <tbody>
            <tr>
              <td>Share 1</td>
              <td>A file named <code>&lt;your-username&gt;_share1.txt</code> in your Google Drive</td>
              <td>You (in your Google account)</td>
            </tr>
            <tr>
              <td>Share 2</td>
              <td>Our database (Supabase)</td>
              <td>Us</td>
            </tr>
            <tr>
              <td>Share 3</td>
              <td>The <code>local_share.enc</code> file you download, encrypted with your master password
                (PBKDF2-SHA256, 600,000 iterations)</td>
              <td>You (on your device). We don't keep a copy.</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>
        <strong>Normal unlock</strong> uses your master password, your <code>local_share.enc</code> file (share 3),
        share 2 and a code from your authenticator app. <strong>Recovery</strong>, if you lose the local file,
        uses Google sign-in to read share 1 from your Drive, share 2 and your authenticator code, then issues a
        new local file. Setting up an authenticator and rotating your vault key also ask you to confirm with the
        Google account linked to the vault.
      </p>

      <h2 id="collect">3. Information we process</h2>
      <h3>Information you provide</h3>
      <ul>
        <li><strong>Vault username</strong>, which you choose. It identifies your vault and names your Drive share file.</li>
        <li>
          <strong>Master password.</strong> It is sent over HTTPS when you create, unlock or recover a vault and is
          used in memory to encrypt or decrypt your local share file. <strong>We never store it.</strong>
        </li>
        <li>
          <strong>Vault entries.</strong> For each saved login we store the <strong>service name</strong> and the
          <strong> service username</strong> as you typed them, and the <strong>password</strong> encrypted
          with a key derived from your vault's master key (Fernet: AES-128-CBC with HMAC-SHA256). The service
          name and service username are <strong>not</strong> encrypted with your vault key. They are protected
          by database access controls only, so don't put secrets in those fields.
        </li>
        <li>
          <strong>Authenticator (TOTP) secret.</strong> It is created when you set up two-factor codes and is stored
          encrypted at rest with a server-side key.
        </li>
      </ul>
      <h3>Information created when you use the service</h3>
      <ul>
        <li><strong>Google account identifier</strong>: the stable, pseudonymous ID (“subject”) of the Google
          account linked to your vault. It is used to check that later recovery and confirmation steps come from
          the same Google account.</li>
        <li><strong>Key material</strong>: share 2, a one-way check value that tells us whether a rebuilt key
          is correct, and a session counter used to sign you out everywhere.</li>
        <li><strong>Short-lived records</strong> for registration, recovery and Google confirmation steps.
          Sensitive fields in these records are encrypted at rest and cleared when the step finishes or expires
          (see <a href="#retention">Retention</a>).</li>
        <li><strong>Security counters</strong> used for rate limiting. They are keyed by a one-way hash of your IP
          address (and of your IP address with the vault username). The IP address itself isn't stored in them.</li>
        <li><strong>Technical logs</strong>: our hosting and database providers record standard request logs
          (such as IP address, time, request path and status code) to operate and secure the service.</li>
      </ul>
      <p>
        <strong>While your vault is unlocked</strong>, the server rebuilds your master key in memory to encrypt
        and decrypt your entries. The rebuilt key goes into an encrypted session token that only our server can
        read. Your browser keeps that token for up to 30 minutes in the current tab. The key isn't written to
        our database.
      </p>

      <h2 id="google">4. Google user data</h2>
      <p>When you sign in with Google, we request these permissions (OAuth scopes):</p>
      <div className="legal-table-wrap">
        <table>
          <thead>
            <tr><th>Scope</th><th>What we do with it</th></tr>
          </thead>
          <tbody>
            <tr>
              <td><code>openid</code></td>
              <td>We verify Google's signed ID token and record the account's identifier (see above) to bind
                the vault to your Google account.</td>
            </tr>
            <tr>
              <td><code>…/auth/drive.file</code></td>
              <td>
                We <strong>create</strong> one file, <code>&lt;your-username&gt;_share1.txt</code>, containing share 1,
                and later <strong>read</strong> it during recovery, authenticator setup or key rotation. With this
                permission Google lets the app see <strong>only files the app itself created</strong>. We cannot
                see, list or change any of your other Drive files.
              </td>
            </tr>
            <tr>
              <td><code>…/auth/userinfo.email</code></td>
              <td>Google includes your email address in the sign-in response. We don't store it, display it
                or use it for any purpose.</td>
            </tr>
            <tr>
              <td><code>…/auth/userinfo.profile</code></td>
              <td>Your basic profile (such as name and picture) may be included in the sign-in response. We don't
                read, store or use it.</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>
        <strong>Google access tokens</strong> are used only while handling the sign-in request that produced them.
        We don't store access tokens or refresh tokens, and we don't access your Drive when you aren't
        actively using one of the flows above. When you rotate your vault key, a new share file is created.
        Earlier share files stay in your Drive until you delete them.
      </p>
      <p>
        <strong>Limited Use.</strong> {APP_NAME}'s use and transfer to any other app of information received from
        Google APIs will adhere to the{' '}
        <a href={USER_DATA_POLICY} target="_blank" rel="noopener noreferrer">Google API Services User Data Policy</a>,
        including the Limited Use requirements. In particular:
      </p>
      <ul>
        <li>We use Google user data only to provide the user-facing features described above.</li>
        <li>We don't sell Google user data, use it for advertising, or transfer it to advertising platforms, data
          brokers or information resellers.</li>
        <li>We don't transfer it to others except as needed to provide the service (our hosting and database
          providers, below), for security purposes, to comply with applicable law, or as part of a merger,
          acquisition or sale of assets with your prior consent.</li>
        <li>No person reads Google user data unless you ask us to for support, it is necessary for security
          purposes (such as investigating abuse), or the law requires it.</li>
        <li>We don't use Google user data to train artificial-intelligence or machine-learning models.</li>
      </ul>
      <p>
        You can remove {APP_NAME}'s access at any time from your Google Account under
        {' '}<a href="https://myaccount.google.com/connections" target="_blank" rel="noopener noreferrer">Third-party apps &amp; services</a>.
        Without that access, recovery through Google won't work until you sign in again.
      </p>

      <h2 id="use">5. How we use information</h2>
      <ul>
        <li>To create, unlock, recover and rotate your vault and to store your vault entries.</li>
        <li>To confirm your identity with Google sign-in and your authenticator code.</li>
        <li>To protect the service: rate limiting, preventing abuse, investigating security incidents.</li>
        <li>To comply with legal obligations.</li>
      </ul>
      <p>We don't use your information for advertising or profiling, and we don't sell or rent it.</p>

      <h2 id="share">6. Service providers and sharing</h2>
      <p>We rely on these providers to run the service. They process data on our behalf:</p>
      <ul>
        <li><strong>Vercel</strong>: hosts the website and runs the backend.</li>
        <li><strong>Supabase</strong>: our database (vault records described above).</li>
        <li><strong>Google</strong>: sign-in (OAuth) and Google Drive storage for share 1, under your own Google
          account. The website also loads fonts from Google Fonts, which receives your IP address and browser
          information when the page loads.</li>
      </ul>
      <p>
        These providers may process data in countries other than yours. We may also disclose information if
        required by law or to protect the security of the service and its users. We don't otherwise share your
        information with third parties.
      </p>

      <h2 id="retention">7. Data retention</h2>
      <div className="legal-table-wrap">
        <table>
          <thead>
            <tr><th>Data</th><th>How long</th></tr>
          </thead>
          <tbody>
            <tr><td>Vault account, share 2, vault entries, authenticator secret, Google account identifier</td>
              <td>Until you ask us to delete your account</td></tr>
            <tr><td>Registration result (your new local share, encrypted at rest)</td>
              <td>Cleared as soon as you download it. If it isn't collected it expires after one hour and is then
              scrubbed automatically.</td></tr>
            <tr><td>Recovery and Google confirmation records</td>
              <td>Valid for 15 minutes. Sensitive fields are cleared when the step finishes. Expired records are
              scrubbed automatically or removed during routine maintenance.</td></tr>
            <tr><td>Session tokens</td><td>Expire after 30 minutes (5 minutes for intermediate steps). “Sign out
              everywhere” invalidates them immediately.</td></tr>
            <tr><td>Rate-limit counters</td><td>Each counter covers a window of a few minutes. Expired counters are removed during routine maintenance.</td></tr>
            <tr><td>Provider request logs</td><td>Kept under the providers' standard log retention</td></tr>
            <tr><td>Share 1 in your Drive and your local file</td><td>Under your control. Delete them whenever you like.</td></tr>
          </tbody>
        </table>
      </div>

      <h2 id="deletion">8. Deleting your data and account</h2>
      <p>
        <strong>To delete your vault account</strong>, email <Mail /> from any address, giving your vault username
        and the subject “Delete my {APP_NAME} account”. Before deleting anything we'll confirm that you control the
        vault, for example by asking you to complete a Google confirmation with the linked account. We'll then
        delete your vault account, share 2, vault entries, authenticator secret and any remaining temporary
        records within 30 days, and confirm by email. Deletion can't be undone, and the vault can't be
        recovered afterwards.
      </p>
      <p>You can also do the following yourself at any time:</p>
      <ul>
        <li>Delete <code>&lt;your-username&gt;_share1.txt</code> from your Google Drive.</li>
        <li>Delete your <code>local_share.enc</code> file.</li>
        <li>Remove {APP_NAME}'s access in your Google Account (see <a href="#google">section 4</a>).</li>
      </ul>
      <div className="legal-callout">
        If you delete <strong>both</strong> the Drive share file and your local file, nobody, including us,
        can unlock your vault, because only one share (share 2) remains.
      </div>

      <h2 id="security">9. Security and its limits</h2>
      <p>What we do to protect your data:</p>
      <ul>
        <li>All traffic uses HTTPS.</li>
        <li>The database refuses public access; only our backend can read it.</li>
        <li>Unlocking requires two shares plus an authenticator code.</li>
        <li>Recovery and sensitive changes require the Google account linked to the vault.</li>
        <li>Attempts are rate-limited, and sessions can be revoked.</li>
      </ul>
      <p>Please understand the limits:</p>
      <ul>
        <li>
          <strong>This is not a zero-knowledge service.</strong> During registration, unlock and recovery, our
          server processes your master password, your local share and the rebuilt master key in memory. Someone
          who compromised our server while you were using it could access that data.
        </li>
        <li>Service names and service usernames in your entries aren't encrypted with your vault key.</li>
        <li>
          If you lose your local file <strong>and</strong> your authenticator, or your Google account <strong>and</strong>
          your authenticator, your vault may be unrecoverable.
        </li>
        <li>
          {APP_NAME} is an independent project. It hasn't had an external security audit and is provided
          without guarantees. Keep separate backups of anything you can't afford to lose.
        </li>
      </ul>
      <p>
        If we learn of a security incident affecting your data, we'll notify affected users without undue
        delay, as required by law, and explain the steps they should take.
      </p>

      <h2 id="browser">10. Browser storage and cookies</h2>
      <p>
        We don't use advertising or analytics cookies or trackers. The app uses your browser's storage only to
        work:
      </p>
      <ul>
        <li>
          <strong>Session storage</strong>, for this tab only, cleared when it closes: the encrypted vault session
          token and its expiry, and one-time values that tie a Google sign-in round trip to your tab.
        </li>
        <li>
          <strong>Local storage</strong>: your vault username, so it can be filled in for you, and small flags
          about which screens you've seen.
        </li>
      </ul>
      <p>Our hosting provider may set strictly necessary cookies for security.</p>

      <h2 id="rights">11. Your choices and rights</h2>
      <p>
        Depending on where you live, you may have rights to access, correct, delete or export your personal data,
        to object to or restrict its processing, and to complain to a data-protection authority. To exercise any
        of these, contact us at <Mail />. We'll respond within 30 days. Most data can be deleted immediately as
        described in <a href="#deletion">section 8</a>.
      </p>

      <h2 id="children">12. Children</h2>
      <p>
        {APP_NAME} isn't directed at children under 13 (or the minimum age in your country) and we don't
        knowingly collect their data. If you believe a child has created a vault, contact us and we'll delete it.
      </p>

      <h2 id="changes">13. Changes to this policy</h2>
      <p>
        We'll update this page and its “Last updated” date when the policy changes. If we change how we use
        Google user data, we'll tell you in the app and ask for your consent before using it in the new way.
      </p>

      <h2 id="contact">14. Contact</h2>
      <p>
        Questions, requests or security reports: <Mail />. See also our <Link to="/terms">Terms of Service</Link>.
      </p>
    </LegalLayout>
  );
}
