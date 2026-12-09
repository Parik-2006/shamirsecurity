import React from 'react';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import './index.css';
import QuantumAppRouter from './QuantumAppRouter.jsx';
import { purgeLegacyStorage } from './session';

// Remove golden keys / recovery passwords stored by the pre-fix frontend.
purgeLegacyStorage();

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <BrowserRouter>
      <QuantumAppRouter />
    </BrowserRouter>
  </StrictMode>
);
