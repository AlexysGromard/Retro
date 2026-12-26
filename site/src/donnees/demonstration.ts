// Données inventées pour la page de présentation : les mêmes à chaque visite, et jamais mêlées à celles d'un compte
import { minuit } from './kilometrage'
import type { PointKilometrage } from './types'

/** Un an de kilométrage : le travail en semaine, des sorties le week-end et quelques longs trajets. */
export function historiqueInvente(maintenant: Date): PointKilometrage[] {
  let kilometrage = 18_240
  return Array.from({ length: 366 }, (_, i) => {
    const jour = minuit(maintenant, i - 365)
    const hasard = Math.abs(Math.sin(i * 12.9898) * 43758.5453) % 1
    const semaine = jour.getDay() % 6 !== 0
    kilometrage += Math.round(hasard > 0.97 ? 180 + hasard * 60 : semaine ? 16 + hasard * 14 : hasard * 46)
    return { jour, kilometrage }
  })
}
