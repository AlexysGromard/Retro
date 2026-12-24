import { lire } from './api'

/** Qui répond des données : réglé au lancement de Rétro (retro/reglages.py), vide si ce n'est pas fait */
export interface Mentions {
  responsable: string
  /** Adresse e-mail */
  contact: string
  hebergeur: string
}

export const lireMentions = (_cle: string, signal: AbortSignal) => lire<Mentions>('/mentions', signal)
