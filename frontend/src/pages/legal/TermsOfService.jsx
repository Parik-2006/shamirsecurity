import React from 'react';
import { Link } from 'react-router-dom';
import LegalLayout, { APP_NAME, PRODUCT_NAME, Mail } from './LegalLayout';

export default function TermsOfService() {
  return (
    <LegalLayout title="Terms of Service">
      <div className="legal-summary" data-tutorial="legal-summary">
        <strong>In short:</strong> {APP_NAME} is a free password vault provided “as is”. You're responsible
        for keeping your master password, your local share file, your authenticator and your Google account safe.
        If you lose enough of them, nobody, including us, can open your vault. Please keep separate backups of
        anything important.
      </div>

      <h2 id="acceptance">1. Acceptance of these terms</h2>
      <p>
        These Terms of Service (“Terms”) govern your use of {APP_NAME} (also shown as “{PRODUCT_NAME}”), its
        website and its backend (the “Service”), provided by the {APP_NAME} project and its developer (“we”,
        “us”). By creating a vault or otherwise using the Service you agree to these Terms and to our{' '}
        <Link to="/privacy">Privacy Policy</Link>. If you don't agree, don't use the Service.
      </p>

      <h2 id="service" data-tutorial="terms-service">2. The Service</h2>
      <p>
        {APP_NAME} stores login credentials in a vault whose master key is split with Shamir Secret Sharing
        into three shares. One share is kept as a file in your Google Drive, one in our database, and one is
        a password-encrypted file you keep. Any two shares rebuild the key. The{' '}
        <Link to="/privacy">Privacy Policy</Link> explains exactly what is stored and where.
      </p>
      <p>The Service is free of charge. We may change, suspend or discontinue features at any time. Where
        practical, we'll give reasonable notice before discontinuing the Service so you can retrieve your
        entries.</p>

      <h2 id="eligibility">3. Eligibility and your account</h2>
      <ul>
        <li>You must be at least 13 years old, or the minimum age required in your country, and able to accept
          these Terms.</li>
        <li>You need a Google account to create a vault. Your use of Google services is also governed by Google's
          own terms.</li>
        <li>Choose a vault username that doesn't impersonate others or contain offensive content.</li>
      </ul>

      <h2 id="responsibilities">4. Your responsibilities</h2>
      <p>The vault's security depends on factors only you control. You're responsible for:</p>
      <ul>
        <li>Choosing a strong master password and keeping it secret. We can't reset or recover it.</li>
        <li>Keeping your <code>local_share.enc</code> file safe and backed up.</li>
        <li>Keeping your authenticator app or device safe.</li>
        <li>Securing the Google account linked to your vault and not deleting its share file unintentionally.</li>
        <li>All activity carried out with your credentials, and for signing out on shared devices.</li>
      </ul>
      <div className="legal-callout">
        Recovery is possible only if you still have the required factors (see the Privacy Policy). If you lose
        too many of them, your vault and its contents are permanently inaccessible. We can't override this:
        that's how the design keeps your vault secure.
      </div>

      <h2 id="acceptable-use">5. Acceptable use</h2>
      <p>You agree not to:</p>
      <ul>
        <li>use the Service for anything unlawful, or to store data you have no right to hold;</li>
        <li>access or attempt to access another person's vault or data;</li>
        <li>probe, scan or test the Service's vulnerabilities, bypass rate limits or security controls, or
          disrupt the Service. Good-faith security research is welcome if you report it to us privately
          first, avoid other users' data and avoid degrading the Service;</li>
        <li>use automated means to create vaults or send excessive requests;</li>
        <li>reverse-engineer the Service in order to attack it, or resell or redistribute it as your own.</li>
      </ul>
      <p>We may suspend or remove vaults involved in abuse or that endanger the Service or other users.</p>

      <h2 id="google">6. Google services</h2>
      <p>
        The Service uses Google sign-in and Google Drive. The Service creates and reads only its own share files,
        as described in the Privacy Policy. Our use of information received from Google APIs follows the{' '}
        <a href="https://developers.google.com/terms/api-services-user-data-policy" target="_blank" rel="noopener noreferrer">Google
        API Services User Data Policy</a>, including the Limited Use requirements. Google isn't responsible for
        the Service.
      </p>

      <h2 id="content">7. Your content</h2>
      <p>
        The entries you store remain yours. You give us only the permission needed to store, encrypt and process
        them so we can provide the Service to you. We don't claim ownership of your content and don't use it for
        any other purpose.
      </p>

      <h2 id="termination">8. Ending your use</h2>
      <p>
        You can stop using the Service at any time and ask us to delete your account as described in the{' '}
        <Link to="/privacy#deletion">Privacy Policy</Link>. Before deleting it, copy out any entries you want to
        keep. We may suspend or end your access if you breach these Terms. Sections 4, 9, 10 and 11 continue to
        apply after your use ends.
      </p>

      <h2 id="disclaimer">9. Disclaimer of warranties</h2>
      <p>
        {APP_NAME} is an independent project that hasn't had an external security audit. To the fullest extent
        permitted by law, the Service is provided <strong>“as is” and “as available”</strong>, without warranties
        of any kind, express or implied, including warranties of merchantability, fitness for a particular
        purpose, non-infringement, availability, or that the Service will be error-free or secure against every
        attack. Don't rely on the Service as the only copy of credentials you can't afford to lose.
      </p>

      <h2 id="liability">10. Limitation of liability</h2>
      <p>
        To the fullest extent permitted by law, we aren't liable for any indirect, incidental, special,
        consequential or punitive damages, or for any loss of data, access, credentials, profits or goodwill,
        arising from your use of or inability to use the Service, including loss of access caused by lost
        passwords, share files, authenticators or Google accounts. Because the Service is free, our total
        liability for any claim relating to the Service is limited to the maximum extent the law allows.
        Nothing in these Terms excludes liability that can't be excluded by law.
      </p>

      <h2 id="indemnity">11. Indemnity</h2>
      <p>
        You agree to indemnify us against claims arising from your breach of these Terms or your misuse of the
        Service, to the extent permitted by law.
      </p>

      <h2 id="changes">12. Changes to these terms</h2>
      <p>
        We may update these Terms. We'll post the new version on this page with a new “Last updated” date and,
        for material changes, give notice in the app. Continuing to use the Service after changes take effect
        means you accept them.
      </p>

      <h2 id="general">13. General</h2>
      <p>
        If any part of these Terms is found unenforceable, the rest stays in effect. Our not enforcing a provision
        isn't a waiver of it. These Terms and the Privacy Policy are the entire agreement between you and us about
        the Service.
      </p>

      <h2 id="contact">14. Contact</h2>
      <p>Questions about these Terms: <Mail />.</p>
    </LegalLayout>
  );
}
