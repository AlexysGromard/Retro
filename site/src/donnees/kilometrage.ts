import type { PointKilometrage } from './types'

export type Periode = 'semaine' | 'mois' | 'annee'

export const PERIODES: Record<Periode, { nom: string; jours: number; libelle: string }> = {
  semaine: { nom: '7 jours', jours: 7, libelle: 'sur 7 jours' },
  mois: { nom: '30 jours', jours: 30, libelle: 'sur 30 jours' },
  annee: { nom: '12 mois', jours: 365, libelle: 'sur 12 mois' },
}

const JOUR_MS = 86_400_000

/** Nombre de jours entre deux dates à minuit, arrondi pour ignorer les changements d'heure. */
const joursEntre = (a: Date, b: Date) => Math.round((b.getTime() - a.getTime()) / JOUR_MS)

export interface Resume {
  points: PointKilometrage[]
  parcourus: number
  moyenneParJour: number
  /** Kilométrage annuel au rythme de la période, arrondi à la centaine (EF-23) */
  projectionAnnuelle: number
}

/**
 * Points de la période, triés par date. Le premier est le dernier relevé d'avant la période :
 * l'écart entre le premier et le dernier point donne la distance parcourue.
 */
export function surPeriode(points: PointKilometrage[], periode: Periode): Resume {
  const dernier = points.at(-1)
  const depart = dernier ? points.findLastIndex((p) => joursEntre(p.jour, dernier.jour) >= PERIODES[periode].jours) : -1
  const choisis = points.slice(Math.max(depart, 0))
  if (!dernier || choisis.length < 2) return { points: choisis, parcourus: 0, moyenneParJour: 0, projectionAnnuelle: 0 }
  const parcourus = dernier.kilometrage - choisis[0].kilometrage
  const moyenneParJour = parcourus / joursEntre(choisis[0].jour, dernier.jour)
  return { points: choisis, parcourus, moyenneParJour, projectionAnnuelle: Math.round((moyenneParJour * 365) / 100) * 100 }
}
