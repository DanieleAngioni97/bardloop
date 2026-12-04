import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  build: {
    // le icone dei suoni restano file a parte: dentro il JS peserebbero 300 kB anche a chi non le vede
    assetsInlineLimit: (file) => (/[\\/]icone-suoni[\\/]/.test(file) ? false : undefined),
  },
  server: {
    host: '127.0.0.1',
    proxy: {
      '/api': 'http://127.0.0.1:8766',
      '/ws': { target: 'ws://127.0.0.1:8766', ws: true },
    },
  },
})
