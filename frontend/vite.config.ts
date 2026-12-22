import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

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
  test: {
    // `npm run test:cov` (make cov): la coverage conta tutti i sorgenti, anche quelli senza test
    coverage: {
      provider: 'v8',
      include: ['src/**/*.{ts,tsx}'],
      exclude: ['src/**/*.test.{ts,tsx}', 'src/**/*.d.ts'],
      reporter: ['text-summary', 'html', 'lcov'],
      // misurate il 2026-12-08 (statements 50,38, branches 51,64, functions 45,13, lines 49,95),
      // arrotondate per difetto: la coverage non deve scendere, si alza quando si scrivono test
      thresholds: { statements: 50, branches: 51, functions: 45, lines: 49 },
    },
  },
})
