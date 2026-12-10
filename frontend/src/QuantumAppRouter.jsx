import { default as App, AuthSuccessPage } from './App';
import React from 'react';
import { Routes, Route, Navigate } from 'react-router-dom';

import VaultPage from './VaultPage';
import RegistrationVaultPage from './RegistrationVaultPage';
import Documentation from './pages/documentation';
import Verification from './pages/verification';
import DownloadShare from './pages/DownloadShare';
import About from './pages/about';
import PrivacyPolicy from './pages/legal/PrivacyPolicy';
import TermsOfService from './pages/legal/TermsOfService';
// Duplicate import removed

// The old left sidebar is gone; its 120 px gutter used to remain on every other page.
function Layout({ children }) {
  return (
    <div style={{ minHeight: '100vh', position: 'relative', zIndex: 1 }}>
      {children}
    </div>
  );
}

export default function QuantumAppRouter() {
  return (
    <Layout>

      <Routes>
        <Route path="/registration-vault" element={<RegistrationVaultPage />} />

        <Route path="/" element={<App />} />


        <Route path="/documentation" element={<Documentation />} />
        <Route path="/verification" element={<Verification />} />
        <Route path="/about" element={<About />} />
        <Route path="/privacy" element={<PrivacyPolicy />} />
        <Route path="/terms" element={<TermsOfService />} />

        <Route path="/auth-success" element={<AuthSuccessPage />} />


        <Route
          path="/vault"
          element={
            localStorage.getItem('justRegistered') === 'true'
              ? <RegistrationVaultPage />
              : <VaultPage />
          }
        />

        <Route path="/download-share" element={<DownloadShare />} />

        {/* fallback */}
        <Route path="*" element={<Navigate to="/" replace />} />

      </Routes>
    </Layout>
  );
}