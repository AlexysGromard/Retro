import type { PalierKilometrage, PointKilometrage } from './types'

export type Periode = 'semaine' | 'mois' | 'annee'

export const PERIODES: Record<Periode, { nom: string; jours: number; libelle: string }> = {
  semaine: { nom: '7 jours', jours: 7, libelle: 'sur 7 jours' },
  mois: { nom: '30 jours', jours: 30, libelle: 'sur 30 jours' },
  annee: { nom: '12 mois', jours: 365, libelle: 'sur 12 mois' },
}

const JOUR_MS = 86_400_000
/** En dessous, une projection sur un an n'aurait pas de sens */
const JOURS_POUR_PROJETER = 7

/** Nombre de jours entre deux dates à minuit, arrondi pour ignorer les changements d'heure. */
export const joursEntre = (a: Date, b: Date) => Math.round((b.getTime() - a.getTime()) / JOUR_MS)

/** Minuit, heure locale, du jour de `d` décalé de `ecart` jours. */
const minuit = (d: Date, ecart = 0) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + ecart)

/**
 * Kilométrage en fin de journée, à partir des paliers triés par date.
 * Entre deux paliers, on ne sait pas quel jour la voiture a roulé : ces jours n'ont pas de point.
 */
export function parJour(paliers: PalierKilometrage[]): PointKilometrage[] {
  if (paliers.length === 0) return []
  const points: PointKilometrage[] = [
    { jour: minuit(paliers[0].depuis, -1), kilometrage: paliers[0].kilometrage, premierReleve: true },
  ]
  for (const { kilometrage, depuis, jusqua } of paliers) {
    for (let jour = minuit(depuis); jour <= jusqua; jour = minuit(jour, 1)) {
      const dernier = points[points.length - 1]
      if (jour > dernier.jour) points.push({ jour, kilometrage })
      else if (jour.getTime() === dernier.jour.getTime()) dernier.kilometrage = kilometrage
    }
  }
  return points
}

export interface Resume {
  points: PointKilometrage[]
  parcourus: number
  moyenneParJour: number
  /** Kilométrage annuel au rythme de la période, arrondi à la centaine (EF-23) ; null avec trop peu de jours */
  projectionAnnuelle: number | null
  /** Jour où commence le calcul, s'il ne correspond pas à la période : historique trop court ou coupure de la collecte */
  depuis: Date | null
}

/**
 * Points de la période, triés par date. Le premier est le dernier relevé d'avant la période :
 * l'écart entre le premier et le dernier point donne la distance parcourue.
 */
export function surPeriode(points: PointKilometrage[], periode: Periode): Resume {
  const dernier = points.at(-1)
  const depart = dernier ? points.findLastIndex((p) => joursEntre(p.jour, dernier.jour) >= PERIODES[periode].jours) : -1
  const choisis = points.slice(Math.max(depart, 0))
  if (!dernier || choisis.length < 2) {
    return { points: choisis, parcourus: 0, moyenneParJour: 0, projectionAnnuelle: null, depuis: null }
  }
  const parcourus = dernier.kilometrage - choisis[0].kilometrage
  const jours = joursEntre(choisis[0].jour, dernier.jour)
  const moyenneParJour = parcourus / jours
  // Le point de départ est placé la veille du premier relevé
  const debut = choisis[0].premierReleve ? minuit(choisis[0].jour, 1) : choisis[0].jour
  return {
    points: choisis,
    parcourus,
    moyenneParJour,
    projectionAnnuelle: jours < JOURS_POUR_PROJETER ? null : Math.round((moyenneParJour * 365) / 100) * 100,
    depuis: jours === PERIODES[periode].jours ? null : debut,
  }
}
