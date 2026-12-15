/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  // La carte (MapLibre) forme un morceau à part d'environ 1,2 Mo, chargé après le reste de l'écran
  build: { chunkSizeWarningLimit: 1300 },
  // Le worker de MapLibre est un module ES
  worker: { format: 'es' },
  test: { environment: 'node' },
})
