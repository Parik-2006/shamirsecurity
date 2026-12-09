import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  build: {
    chunkSizeWarningLimit: 1500, // Increase limit to suppress warning for large bundles
  },
  server: {
    port: 3000,
    proxy: {
      // Local development: run the Flask backend on :8080 (python backend/app.py)
      // and leave VITE_API_URL empty so the browser uses same-origin /api.
      '/api': 'http://127.0.0.1:8080',
    },
  },
})
