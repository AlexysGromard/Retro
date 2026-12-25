import { dureeMs, metres } from './trajets'
import type { Coordonnees, Releve } from './types'

// Seuils à confirmer avec de vrais pleins.

/** En dessous, la jauge a pu bouger seule : pente, température, arrondi au litre */
const HAUSSE_L = 4
/** Une valeur qui dure moins n'est pas confirmée, comme dans trajets.ts */
const PASSAGE_MS = 30 * 60_000
/** Aucune voiture ne consomme plus : une baisse plus rapide est une erreur de la jauge */
const CONSOMMATION_MAX = 0.25
/** Distance entre la voiture et la position officielle de la station, qui est souvent celle de son adresse */
const PRES_M = 200
/** Deux stations aussi proches l'une que l'autre, de chaque côté d'une route par exemple : on ne sait pas laquelle */
const ECART_M = 50
/** Plus longtemps garée, la voiture était sans doute chez son conducteur, même si une station est à côté */
const ARRET_MAX_MS = 2 * 3_600_000
/** Stations proposées à l'utilisateur, s'il précise laquelle */
const AUTOUR_M = 5000, PROPOSEES = 20
/** La jauge compte en litres : sur une courte distance, l'arrondi fausserait la moyenne */
const KM_POUR_MOYENNE = 200

export const CARBURANTS = { E10: 'SP95-E10', SP95: 'SP95', SP98: 'SP98', E85: 'E85', Gazole: 'Gazole', GPLc: 'GPL' }
export type Carburant = keyof typeof CARBURANTS

/** Période pendant laquelle la jauge et le compteur n'ont pas changé */
export interface Niveau { depuis: Date; jusqua: Date; kilometrage: number | null; litres: number; autonomieKm: number | null }

/** Hausse de la jauge. `vuLe` ne change plus ensuite : il désigne ce plein. */
export interface Plein { vuLe: Date; avant: Niveau; apres: Niveau }

const kmEntre = (a: Niveau, b: Niveau) => (a.kilometrage && b.kilometrage ? Math.max(b.kilometrage - a.kilometrage, 0) : 0)

/** La jauge a plus baissé que ce que la voiture a pu brûler */
const baisseImpossible = (a: Niveau, b: Niveau) => a.litres - b.litres >= HAUSSE_L + kmEntre(a, b) * CONSOMMATION_MAX

/** Pleins reconnus dans des niveaux triés par date, du plus ancien au plus récent. */
export function detecterPleins(niveaux: Niveau[]): Plein[] {
  const pleins: Plein[] = []
  let bas: Niveau | undefined
  /** Niveau d'avant une baisse impossible, tant qu'elle n'a pas duré */
  let suspect: Niveau | undefined
  let precedent: Niveau | undefined
  for (const n of niveaux) {
    const dernier = pleins.at(-1)
    if (!bas || !precedent) bas = n
    else if (dernier && dernier.apres === precedent && n.kilometrage === precedent.kilometrage && n.litres > precedent.litres) {
      // La jauge monte en plusieurs fois
      dernier.apres = bas = n
    } else if (n.litres - bas.litres >= HAUSSE_L) {
      const passager = n.depuis.getTime() - bas.depuis.getTime() < PASSAGE_MS
      const retour = suspect && passager && n.litres - suspect.litres < HAUSSE_L
      if (!retour) pleins.push({ vuLe: n.depuis, avant: { ...bas, jusqua: precedent.jusqua }, apres: n })
      bas = n
      suspect = undefined
    } else if (dernier?.apres === precedent && baisseImpossible(precedent, n) && n.litres - dernier.avant.litres < HAUSSE_L
      && n.depuis.getTime() - dernier.vuLe.getTime() < PASSAGE_MS) {
      // Une hausse qui ne dure pas n'était pas un plein
      pleins.pop()
      bas = n
    } else if (n.litres <= bas.litres || n.kilometrage !== bas.kilometrage) {
      // Sans avoir roulé, une petite hausse peut être le début d'une grande
      suspect = baisseImpossible(precedent, n) ? precedent : undefined
      bas = n
    }
    precedent = n
  }
  return pleins
}

/**
 * Litres ajoutés, arrondis. La voiture n'envoie son niveau qu'en arrivant : on compte aussi ce qu'elle a brûlé depuis le
 * dernier relevé, d'après sa propre autonomie.
 */
export function litresAjoutes({ avant, apres }: Plein): number {
  const parKm = apres.autonomieKm ? Math.min(apres.litres / apres.autonomieKm, CONSOMMATION_MAX) : 0
  return Math.round(apres.litres - avant.litres + kmEntre(avant, apres) * parKm)
}

/** Litres aux 100 km d'après la jauge, sans compter les moments où l'on a fait le plein ; null si la distance est trop courte. */
export function consommation(niveaux: Niveau[], pleins: Plein[]): number | null {
  let km = 0, litres = 0
  niveaux.slice(1).forEach((n, i) => {
    const avant = niveaux[i]
    const plein = pleins.some((p) => avant.depuis >= p.avant.depuis && n.depuis <= p.apres.depuis)
    const erreur = n.litres - avant.litres >= HAUSSE_L || baisseImpossible(avant, n)
    // Des relevés ont manqué : un plein a pu passer inaperçu
    const coupure = n.depuis.getTime() - avant.jusqua.getTime() > PASSAGE_MS
    if (plein || erreur || coupure) return
    km += kmEntre(avant, n)
    litres += avant.litres - n.litres
  })
  return km >= KM_POUR_MOYENNE && litres > 0 ? (litres / km) * 100 : null
}

export interface Arret { position: Coordonnees; arriveeLe: Date }

/**
 * Où la voiture s'est arrêtée juste avant que la jauge monte ; null si ce n'est pas sûr.
 * Le compteur dit quels relevés vont ensemble : le même qu'au dernier niveau bas.
 */
export function arretDuPlein({ avant, apres }: Plein, releves: Releve[]): Arret | null {
  // Des relevés ont manqué : la voiture a pu s'arrêter ailleurs
  if (!avant.kilometrage || apres.depuis.getTime() - avant.jusqua.getTime() > PASSAGE_MS) return null
  const premier = releves.findIndex((r) => r.kilometrage === avant.kilometrage)
  if (premier < 0) return null
  const vusLe = releves[premier].depuis.getTime()
  for (const r of releves.slice(premier)) {
    if (r.depuis > apres.depuis) break
    if (!r.position) continue
    const arrivee = Math.min(r.position.transmiseLe?.getTime() ?? Infinity, r.depuis.getTime())
    // Position d'avant ce trajet, que Renault n'a pas encore remplacée
    if (arrivee < vusLe - PASSAGE_MS) continue
    const arret = apres.depuis.getTime() - arrivee - dureeMs(kmEntre(avant, apres), 50)
    return arret <= ARRET_MAX_MS ? { position: r.position.coordonnees, arriveeLe: new Date(arrivee) } : null
  }
  return null
}

/** Longitude, latitude, adresse et ville, par numéro (retro/prix.py) */
export type Stations = Record<string, [number, number, string, string]>
/** Millièmes d'euro et date du prix à l'heure de Paris, par numéro de station */
export type Prix = Record<string, [number, string]>

export interface Station { id: string; adresse: string; ville: string; metres: number }

/** Stations qui vendent ce carburant, de la plus proche à la plus éloignée de l'un de ces lieux. */
export function stationsAutour(lieux: Coordonnees[], stations: Stations, prix: Prix): Station[] {
  return Object.entries(stations).flatMap(([id, [longitude, latitude, adresse, ville]]) => {
    // Calcul rapide d'abord : il y a près de 10 000 stations
    const proches = prix[id] ? lieux.filter((l) => Math.abs(l[1] - latitude) < 0.05 && Math.abs(l[0] - longitude) < 0.1) : []
    const distance = Math.min(...proches.map((l) => metres(l, [longitude, latitude])))
    return distance <= AUTOUR_M ? [{ id, adresse, ville, metres: distance }] : []
  }).sort((a, b) => a.metres - b.metres).slice(0, PROPOSEES)
}

/** Station du plein, parmi celles qui entourent l'arrêt. Dans le doute, aucune : c'est à l'utilisateur de le dire. */
export function choisirStation(proches: Station[]): Station | null {
  const [premiere, seconde] = proches
  if (!premiere || premiere.metres > PRES_M) return null
  return seconde && seconde.metres <= PRES_M && seconde.metres - premiere.metres < ECART_M ? null : premiere
}

const horloge = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Europe/Paris', dateStyle: 'short', timeStyle: 'short' })
/** « 2026-12-24T08:05 » à l'heure de Paris, comme les dates des prix */
export const aParis = (d: Date) => horloge.format(d).replace(' ', 'T')

export const veille = (jour: string) => new Date(Date.parse(jour) - 86_400_000).toISOString().slice(0, 10)

/** Prix en euros affiché à ce moment. Le fichier du jour ne garde que le dernier prix : s'il est plus récent, celui de la veille. */
export function prixAffiche(id: string, moment: Date, jour: Prix | null, avant: Prix | null): number | null {
  const duJour = jour?.[id]
  const choisi = duJour && duJour[1] <= aParis(moment) ? duJour : avant?.[id] ?? duJour
  return choisi ? choisi[0] / 1000 : null
}

/** Ce que l'utilisateur a corrigé ; ce qui manque reste estimé. Une station vide : elle n'est pas dans la liste. */
export interface Correction { station?: string; litres?: number; montant?: number }

export function lireCorrection(lue: unknown): Correction {
  const c = (typeof lue === 'object' && lue ? lue : {}) as Record<string, unknown>
  const positif = (n: unknown) => (typeof n === 'number' && Number.isFinite(n) && n > 0 ? n : undefined)
  return { station: typeof c.station === 'string' ? c.station : undefined, litres: positif(c.litres), montant: positif(c.montant) }
}

export interface Depense { litres: number; prixLitre: number | null; montant: number | null }

export function depense(litresEstimes: number, prix: number | null, { litres = litresEstimes, montant }: Correction): Depense {
  if (montant !== undefined) return { litres, montant, prixLitre: montant / litres }
  return { litres, prixLitre: prix, montant: prix === null ? null : litres * prix }
}
