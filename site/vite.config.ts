/// <reference types="vitest/config" />
import { cpSync } from 'node:fs'
import { relative } from 'node:path'
import { fileURLToPath } from 'node:url'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

const API = `http://127.0.0.1:${process.env.RETRO_PORT ?? 8000}`
const LOCALES = ['127.0.0.1', '::1', '::ffff:127.0.0.1']

/**
 * Copie public/ sans le fond de carte, que l'API sert elle-même : il pèse plusieurs Go.
 * Ces fichiers gardent leur nom, car le navigateur les cherche à une adresse fixe : icônes, manifeste, page hors ligne.
 */
const publics: Plugin = {
  name: 'publics',
  apply: 'build',
  // Après l'écriture du site, qui vide d'abord le dossier
  writeBundle({ dir }) {
    const dossier = fileURLToPath(new URL('public', import.meta.url))
    const garder = (source: string) => relative(dossier, source) !== 'carte'
    cpSync(dossier, dir!, { recursive: true, filter: garder })
  },
}

export default defineConfig({
  plugins: [react(), publics],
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
    copyPublicDir: false, // remplacé par le module « publics », plus haut
    // La carte (MapLibre) forme un morceau à part d'environ 1,2 Mo, chargé après le reste de l'écran
    chunkSizeWarningLimit: 1300,
  },
  // Le worker de MapLibre est un module ES
  worker: { format: 'es' },
  // À l'heure de Paris partout, pour vérifier aussi les changements d'heure
  test: { environment: 'node', env: { TZ: 'Europe/Paris' } },
})
