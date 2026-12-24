/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const API = `http://127.0.0.1:${process.env.RETRO_PORT ?? 8000}`
const LOCALES = ['127.0.0.1', '::1', '::ffff:127.0.0.1']

export default defineConfig({
  plugins: [react()],
  server: {
    // L'API est servie à la même adresse que le site. Seul cet ordinateur peut la joindre,
    // même si le site est ouvert au réseau par erreur (--host), car il serait sans HTTPS.
    proxy: {
      '/api': {
        target: API,
        // Transmet le nom d'hôte d'origine, que l'API vérifie (retro/api.py)
        changeOrigin: false,
        // false : Vite répond 404 sans transmettre la demande
        bypass: (requete) => (LOCALES.includes(requete.socket.remoteAddress ?? '') ? undefined : false),
      },
    },
    // Par défaut, Vite laisse tout site ouvert sur localhost lire ses réponses, donc la position de la voiture
    cors: false,
  },
  build: {
    // L'API sert le fond de carte depuis public/carte : inutile d'en copier plusieurs Go à chaque construction
    copyPublicDir: false,
    // La carte (MapLibre) forme un morceau à part d'environ 1,2 Mo, chargé après le reste de l'écran
    chunkSizeWarningLimit: 1300,
  },
  // Le worker de MapLibre est un module ES
  worker: { format: 'es' },
  // À l'heure de Paris partout, pour vérifier aussi les changements d'heure
  test: { environment: 'node', env: { TZ: 'Europe/Paris' } },
})
