import type { EtatVehicule } from './types'

/** Au-delà d'une heure, plusieurs relevés ont été manqués : le collecteur en fait un toutes les 10 minutes */
const ANCIEN_MS = 3_600_000

export const releveAncien = (etat: EtatVehicule, maintenant: Date) => maintenant.getTime() - etat.releveLe.getTime() > ANCIEN_MS
