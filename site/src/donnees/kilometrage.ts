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
/** Une valeur qui dure au moins ce temps n'est pas une erreur de passage, comme dans trajets.ts */
const CONFIRMEE_MS = 30 * 60_000

/** Nombre de jours entre deux dates à minuit, arrondi pour ignorer les changements d'heure. */
export const joursEntre = (a: Date, b: Date) => Math.round((b.getTime() - a.getTime()) / JOUR_MS)

/** Minuit, heure locale, du jour de `d` décalé de `ecart` jours. */
export const minuit = (d: Date, ecart = 0) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + ecart)

/**
 * Un compteur ne recule pas : retire ce qui n'est vu qu'un moment et contredit la valeur d'avant ou d'après.
 * Zéro est une valeur manquante chez Renault.
 */
export function sansErreurs(paliers: PalierKilometrage[]): PalierKilometrage[] {
  const gardes: PalierKilometrage[] = []
  const lus = paliers.filter((p) => p.kilometrage > 0)
  const passager = (p: PalierKilometrage) => p.jusqua.getTime() - p.depuis.getTime() < CONFIRMEE_MS
  lus.forEach((p, i) => {
    const avant = gardes.at(-1)?.kilometrage ?? 0
    // Une valeur de passage plus basse que celle d'avant est elle-même fausse : elle ne contredit rien
    const apres = () => lus.find((q, j) => j > i && (q.kilometrage >= avant || !passager(q)))?.kilometrage ?? Infinity
    if (!passager(p) || (p.kilometrage >= avant && p.kilometrage <= apres())) gardes.push(p)
  })
  return gardes
}

/** Distance entre le premier et le dernier point. Si le compteur a reculé pour de bon, on repart de sa nouvelle valeur. */
function parcourusEntre(points: PointKilometrage[]): number {
  const reculs = points.reduce((somme, p, i) => somme + Math.max((points[i - 1]?.kilometrage ?? 0) - p.kilometrage, 0), 0)
  return points[points.length - 1].kilometrage - points[0].kilometrage + reculs
}

/**
 * Kilométrage en fin de journée, à partir des paliers triés par date.
 * Entre deux paliers, on ne sait pas quel jour la voiture a roulé : ces jours n'ont pas de point.
 */
export function parJour(tous: PalierKilometrage[]): PointKilometrage[] {
  const paliers = sansErreurs(tous)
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
  const parcourus = parcourusEntre(choisis)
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

/** Durée regroupée par chaque barre du graphique des distances */
export type Pas = 'jour' | 'semaine' | 'mois'

/** Nombre de barres affichées */
const BARRES: Record<Pas, number> = { jour: 14, semaine: 12, mois: 12 }

/** Premier jour de la période de `d`, décalée de `ecart` périodes. Les semaines commencent le lundi. */
export function debutDe(d: Date, pas: Pas, ecart = 0): Date {
  if (pas === 'jour') return minuit(d, ecart)
  if (pas === 'semaine') return minuit(d, ecart * 7 - (d.getDay() + 6) % 7)
  return new Date(d.getFullYear(), d.getMonth() + ecart, 1)
}

export interface Barre {
  /** Premier et dernier jours de la période */
  debut: Date
  fin: Date
  /** null si la période n'a aucun relevé */
  distance: number | null
  /** Dernier jour relevé avant la période, si des jours manquent entre les deux : leurs kilomètres sont comptés ici */
  depuis: Date | null
  /** Dernier jour relevé, si la fin de la période manque : les kilomètres suivants sont comptés dans une autre barre */
  jusqua: Date | null
  /** Jour du tout premier relevé, s'il est dans la période : elle est incomplète */
  premierReleve: Date | null
  enCours: boolean
}

/** Points de la période, précédés du dernier d'avant, d'où part son premier trajet. */
function tranche(points: PointKilometrage[], debut: Date, fin: Date): PointKilometrage[] {
  return points.slice(Math.max(points.findLastIndex((p) => p.jour < debut), 0), points.findLastIndex((p) => p.jour <= fin) + 1)
}

/** Kilomètres faits du premier au dernier jour, compris, d'après le compteur seul. */
export function auCompteur(points: PointKilometrage[], debut: Date, fin: Date): number {
  const choisis = tranche(points, debut, fin)
  return choisis.length ? parcourusEntre(choisis) : 0
}

/**
 * Distances par jour, semaine ou mois (EF-22), de la plus ancienne à celle en cours, à partir des points de parJour().
 * Leur somme est toujours l'écart du compteur entre la veille de la première barre et le dernier relevé.
 */
export function distances(points: PointKilometrage[], pas: Pas, maintenant: Date): Barre[] {
  if (points.length < 2) return []
  const premierJour = points[1].jour // points[0] est placé la veille du premier relevé
  const derniereBarre = debutDe(maintenant, pas)
  const barres: Barre[] = []
  for (let i = 1 - BARRES[pas]; i <= 0; i++) {
    const debut = debutDe(derniereBarre, pas, i), suivante = debutDe(derniereBarre, pas, i + 1)
    if (suivante <= premierJour) continue
    const fin = minuit(suivante, -1), enCours = i === 0
    const choisis = tranche(points, debut, fin)
    const avant = choisis[0], dernier = choisis[choisis.length - 1]
    const releve = dernier.jour >= debut
    barres.push({
      debut,
      fin,
      distance: releve ? parcourusEntre(choisis) : null,
      depuis: releve && joursEntre(avant.jour, debut) > 1 ? avant.jour : null,
      // Le relevé d'aujourd'hui peut ne pas être encore arrivé
      jusqua: releve && joursEntre(dernier.jour, enCours ? minuit(maintenant, -1) : fin) > 0 ? dernier.jour : null,
      premierReleve: premierJour >= debut ? premierJour : null,
      enCours,
    })
  }
  return barres
}

/** Périodes d'avant le premier relevé. Leur place reste vide : le graphique garde la même échelle de temps, même au premier jour. */
export function avantSuivi(barres: Barre[], pas: Pas): Pick<Barre, 'debut' | 'fin'>[] {
  const manquantes = BARRES[pas] - barres.length
  return barres.length === 0 ? [] : Array.from({ length: manquantes }, (_, i) => ({
    debut: debutDe(barres[0].debut, pas, i - manquantes), fin: minuit(debutDe(barres[0].debut, pas, i - manquantes + 1), -1),
  }))
}

/** Distance moyenne des périodes entières et entièrement relevées ; null s'il y en a moins de deux. */
export function moyenne(barres: Barre[]): number | null {
  const completes = barres.filter((b) => b.distance !== null && !b.enCours && !b.depuis && !b.jusqua && !b.premierReleve)
  return completes.length < 2 ? null : completes.reduce((somme, b) => somme + (b.distance ?? 0), 0) / completes.length
}

/** Valeurs rondes de l'axe, de 0 jusqu'au-dessus du maximum : 4 intervalles au plus. */
export function graduations(maximum: number): number[] {
  const voulu = Math.max(maximum / 4, 1)
  const dizaine = 10 ** Math.floor(Math.log10(voulu))
  const ecart = [1, 2, 5, 10].map((n) => n * dizaine).find((n) => n >= voulu) ?? voulu
  return Array.from({ length: Math.max(Math.ceil(maximum / ecart), 1) + 1 }, (_, i) => i * ecart)
}
