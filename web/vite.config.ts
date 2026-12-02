import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The dashboard calls the FastAPI backend through /api (proxied in dev, so no CORS setup is needed).
// VITE_FIXTURES=1 serves the JSON in src/fixtures instead (offline demo; produce with `ers dump-fixtures`).
export default defineConfig({
  build: { chunkSizeWarningLimit: 1200 },
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: process.env.ERS_API_URL ?? 'http://127.0.0.1:8000',
        changeOrigin: true,
        rewrite: (p) => p.replace(/^\/api/, ''),
      },
    },
  },
})
