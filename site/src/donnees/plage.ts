import { debutDe, minuit, type Pas } from './kilometrage'

/** Période dont on montre les trajets (EF-14) */
export interface Plage {
  genre: Pas | 'dates'
  /** Premier et dernier jours, compris */
  debut: Date
  fin: Date
}

export const plageDe = (pas: Pas, d: Date): Plage => ({ genre: pas, debut: debutDe(d, pas), fin: minuit(debutDe(d, pas, 1), -1) })

/** Période suivante (1) ou précédente (-1). Sans effet sur des dates choisies. */
export const decaler = (p: Plage, sens: 1 | -1): Plage => (p.genre === 'dates' ? p : plageDe(p.genre, debutDe(p.debut, p.genre, sens)))

/** Un trajet compte le jour de son arrivée, comme ses kilomètres dans distances(). */
export const dePlage = ({ fin }: { fin: Date }, p: Plage) => fin >= p.debut && fin < minuit(p.fin, 1)

const deux = (n: number) => String(n).padStart(2, '0')

/** « 2026-12-24 », à l'heure locale, comme dans un champ de date */
export const enTexte = (d: Date) => `${d.getFullYear()}-${deux(d.getMonth() + 1)}-${deux(d.getDate())}`

/** null si la date n'existe pas, ou pendant la saisie de l'année (« 0002 ») */
export function enDate(texte: string): Date | null {
  const [, a, m, j] = /^(2\d{3})-(\d\d)-(\d\d)$/.exec(texte) ?? []
  const date = new Date(Number(a), Number(m) - 1, Number(j))
  return a && enTexte(date) === texte ? date : null
}

/**
 * Partie de l'adresse après « # » : la période survit à un rechargement et au bouton « précédent ».
 * Le navigateur ne l'envoie pas au serveur.
 */
export const ancreDe = ({ genre, debut, fin }: Plage) => `#${genre}=${enTexte(debut)}${genre === 'dates' ? `,${enTexte(fin)}` : ''}`

export function lirePlage(ancre: string): Plage | null {
  const [, genre, dates] = /^#(jour|semaine|mois|dates)=(.+)$/.exec(ancre) ?? []
  if (!genre) return null
  const [debut, fin, ...reste] = dates.split(',').map(enDate)
  if (!debut || reste.length) return null
  if (genre !== 'dates') return fin === undefined ? plageDe(genre as Pas, debut) : null
  return fin && debut <= fin ? { genre, debut, fin } : null
}
