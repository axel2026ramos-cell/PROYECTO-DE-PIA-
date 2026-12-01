import { defineConfig } from '@playwright/test'

// La carpeta pruebas_equivalencia/ va DENTRO de la raíz del prototipo
// (al lado de package.json, index.html y vite.config.js).
// Si el servidor de Vite ya está corriendo (npm run dev), se reutiliza.
export default defineConfig({
  testDir: './tests',
  timeout: 60_000,
  workers: 1,               // casos en serie: evidencia ordenada y reproducible
  retries: 0,               // sin reintentos: un fallo es un fallo
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    baseURL: 'http://localhost:5173/-Prototipo-Dicapri-V20-4/',
    viewport: { width: 1440, height: 900 },
    screenshot: 'off'
  },
  webServer: {
    command: 'npm run dev',
    cwd: '..',
    url: 'http://localhost:5173/-Prototipo-Dicapri-V20-4/',
    reuseExistingServer: true,
    timeout: 120_000
  }
})
