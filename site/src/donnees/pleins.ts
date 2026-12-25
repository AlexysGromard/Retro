import { sansErreurs as compteurSansErreurs } from './kilometrage'
import { dureeMs, metres } from './trajets'
import type { Coordonnees, PalierKilometrage, Releve } from './types'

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
/** `compteurFaux` : le compteur était absent ou faux, et a été remplacé par le dernier qui était juste */
type NiveauCorrige = Niveau & { compteurFaux?: boolean }

export interface Plein {
  /** Relevé qui a montré la hausse. Il désigne ce plein, et ne change plus ensuite. */
  vuLe: Date
  /** Relevé qui a montré la fin de la hausse : la jauge monte parfois en plusieurs fois */
  finLe: Date
  avant: NiveauCorrige
  /** Niveau atteint, avec le compteur du premier relevé qui a montré la hausse */
  apres: Niveau
  /** Temps passé ensuite sans rouler, d'après les relevés connus */
  resteeMs: number
}

const kmEntre = (a: Niveau, b: Niveau) => (a.kilometrage && b.kilometrage ? Math.max(b.kilometrage - a.kilometrage, 0) : 0)

/** La jauge a plus baissé que ce que la voiture a pu brûler */
const baisseImpossible = (a: Niveau, b: Niveau) => a.litres - b.litres >= HAUSSE_L + kmEntre(a, b) * CONSOMMATION_MAX

/** Des relevés ont manqué entre ces deux dates : la voiture a pu rouler, s'arrêter ou faire un plein sans qu'on le voie */
const coupure = (vuEncoreLe: Date, vuLe: Date) => vuLe.getTime() - vuEncoreLe.getTime() > PASSAGE_MS

/** Remplace un compteur absent ou faux par le dernier qui était juste : la jauge, elle, reste utile. */
function compteurCorrige(niveaux: Niveau[]): NiveauCorrige[] {
  const paliers: PalierKilometrage[] = []
  const palierDe = niveaux.map(({ kilometrage, depuis, jusqua }) => {
    if (!kilometrage) return undefined
    if (paliers.at(-1)?.kilometrage === kilometrage) paliers[paliers.length - 1].jusqua = jusqua
    else paliers.push({ kilometrage, depuis, jusqua })
    return paliers.at(-1)
  })
  const justes = new Set(compteurSansErreurs(paliers))
  let dernier: number | null = null
  return niveaux.map((n, i) => {
    const palier = palierDe[i]
    if (!palier || !justes.has(palier)) return { ...n, kilometrage: dernier, compteurFaux: true }
    dernier = palier.kilometrage
    return n
  })
}

/** Regroupe les niveaux identiques, et retire les valeurs de passage : trop hautes ou trop basses, puis corrigées aussitôt. */
function sansErreurs(niveaux: Niveau[]): NiveauCorrige[] {
  const gardes: NiveauCorrige[] = []
  for (const n of compteurCorrige(niveaux)) {
    // Du plus récent au plus ancien, un niveau après lequel tout n'aurait été qu'une erreur
    for (let i = gardes.length - 2; i >= 0 && n.depuis.getTime() - gardes[i + 1].depuis.getTime() < PASSAGE_MS; i--) {
      const dernier = gardes[gardes.length - 1]
      const tropHaut = gardes[i + 1].litres - gardes[i].litres >= HAUSSE_L && baisseImpossible(dernier, n)
      const tropBas = baisseImpossible(gardes[i], gardes[i + 1]) && n.litres - dernier.litres >= HAUSSE_L
      if (tropHaut || tropBas) {
        gardes.length = i + 1
        gardes[i] = { ...gardes[i], jusqua: dernier.jusqua } // la voiture était bien relevée pendant ce temps
        break
      }
    }
    const dernier = gardes.at(-1)
    if (dernier && dernier.litres === n.litres && dernier.kilometrage === n.kilometrage) {
      gardes[gardes.length - 1] = { ...n, depuis: dernier.depuis, compteurFaux: dernier.compteurFaux && n.compteurFaux }
    } else gardes.push(n)
  }
  return gardes
}

/** Pleins reconnus dans des niveaux triés par date, du plus ancien au plus récent. */
export function detecterPleins(tous: Niveau[]): Plein[] {
  const niveaux = sansErreurs(tous)
  const pleins: Plein[] = []
  let bas = niveaux[0]
  niveaux.slice(1).forEach((n, i) => {
    const precedent = niveaux[i], dernier = pleins.at(-1)
    const gareeAuPlein = dernier && n.kilometrage === dernier.apres.kilometrage
    if (gareeAuPlein) dernier.resteeMs = n.jusqua.getTime() - dernier.vuLe.getTime()
    if (gareeAuPlein && n.litres > dernier.apres.litres && n.depuis.getTime() - dernier.vuLe.getTime() < PASSAGE_MS) {
      // La jauge monte en plusieurs fois
      dernier.finLe = n.depuis
      dernier.apres = { ...dernier.apres, litres: n.litres, autonomieKm: n.autonomieKm }
      bas = n
    } else if (n.litres - bas.litres >= HAUSSE_L) {
      const avant = { ...bas, jusqua: precedent.jusqua }
      pleins.push({ vuLe: n.depuis, finLe: n.depuis, avant, apres: n, resteeMs: n.jusqua.getTime() - n.depuis.getTime() })
      bas = n
    } else if (n.litres <= bas.litres || n.kilometrage !== bas.kilometrage) {
      // Sans avoir roulé, une petite hausse peut être le début d'une grande
      bas = n
    }
  })
  return pleins
}

/**
 * Litres ajoutés, arrondis. La voiture n'envoie son niveau qu'en arrivant : on compte aussi ce qu'elle a brûlé depuis le
 * dernier relevé, d'après sa propre autonomie. Sauf après une coupure : d'autres pleins ont pu passer inaperçus.
 */
export function litresAjoutes({ vuLe, avant, apres }: Plein): number {
  const parKm = apres.autonomieKm ? Math.min(apres.litres / apres.autonomieKm, CONSOMMATION_MAX) : 0
  return Math.round(apres.litres - avant.litres + (coupure(avant.jusqua, vuLe) ? 0 : kmEntre(avant, apres) * parKm))
}

/** Litres aux 100 km d'après la jauge, sans compter les moments où l'on a fait le plein ; null si la distance est trop courte. */
export function consommation(tous: Niveau[], pleins: Plein[]): number | null {
  const niveaux = sansErreurs(tous)
  let km = 0, litres = 0
  niveaux.slice(1).forEach((n, i) => {
    const avant = niveaux[i]
    const plein = pleins.some((p) => avant.depuis >= p.avant.depuis && n.depuis <= p.finLe)
    const erreur = n.litres - avant.litres >= HAUSSE_L || baisseImpossible(avant, n)
    if (plein || erreur || coupure(avant.jusqua, n.depuis)) return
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
export function arretDuPlein({ vuLe, avant, apres }: Plein, releves: Releve[]): Arret | null {
  if (!avant.kilometrage || avant.compteurFaux || coupure(avant.jusqua, vuLe)) return null
  const premier = releves.findIndex((r) => r.kilometrage === avant.kilometrage)
  if (premier < 0) return null
  const vusLe = releves[premier].depuis.getTime()
  for (const r of releves.slice(premier)) {
    // Déjà repartie : ce relevé montre l'arrêt suivant. Un compteur plus bas, lui, est faux ou absent.
    if (r.depuis > vuLe || (r.kilometrage ?? 0) > avant.kilometrage) break
    if (!r.position) continue
    const arrivee = Math.min(r.position.transmiseLe?.getTime() ?? Infinity, r.depuis.getTime())
    // Position d'avant ce trajet, que Renault n'a pas encore remplacée
    if (arrivee < vusLe - PASSAGE_MS) continue
    const arret = vuLe.getTime() - arrivee - dureeMs(kmEntre(avant, apres), 50)
    return arret <= ARRET_MAX_MS ? { position: r.position.coordonnees, arriveeLe: new Date(arrivee) } : null
  }
  return null
}

/** Longitude, latitude, adresse et ville, par numéro (retro/prix.py) */
export type Stations = Record<string, [number, number, string, string]>
/** Millièmes d'euro, ou null si le prix est trop ancien, et sa date à l'heure de Paris, par numéro de station */
export type Prix = Record<string, [number | null, string]>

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

/** La plus proche de l'arrêt ; null si elle est trop loin, ou si une autre est presque aussi proche. */
export function choisirStation(proches: Station[]): Station | null {
  const [premiere, seconde] = proches
  if (!premiere || premiere.metres > PRES_M) return null
  return seconde && seconde.metres <= PRES_M && seconde.metres - premiere.metres < ECART_M ? null : premiere
}

export interface Lieu {
  arret: Arret | null
  /** null dans le doute : c'est à l'utilisateur de le dire */
  station: Station | null
  /** De quoi la préciser, de la plus proche à la plus éloignée */
  proches: Station[]
}

/** Station du plein, à partir des relevés qui entourent la hausse. */
export function trouverStation(plein: Plein, releves: Releve[], stations: Stations, prix: Prix): Lieu {
  const { avant, apres, vuLe, resteeMs } = plein
  const arret = arretDuPlein(plein, releves)
  const autour = (lieux: Coordonnees[]) => stationsAutour(lieux, stations, prix)
  // La hausse vient d'habitude du trajet suivant. Mais si la voiture est vite repartie, elle a pu l'envoyer de la station.
  const suivant = kmEntre(avant, apres) > 0 && resteeMs <= ARRET_MAX_MS
    ? releves.findLast((r) => r.position && r.kilometrage === apres.kilometrage && r.depuis >= vuLe)?.position?.coordonnees
    : undefined
  const station = arret && choisirStation(autour([arret.position]))
  const autre = suivant && autour([suivant]).find((s) => s.metres <= PRES_M && s.id !== station?.id)
  const lieux = arret ? [arret.position, ...(autre ? [suivant] : [])]
    : releves.flatMap((r) => (r.position && r.depuis.getTime() <= vuLe.getTime() + PASSAGE_MS ? [r.position.coordonnees] : []))
  return { arret, station: autre ? null : station, proches: autour(lieux) }
}

const horloge = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Europe/Paris', dateStyle: 'short', timeStyle: 'short' })
/** « 2026-12-24T08:05 » à l'heure de Paris, comme les dates des prix */
export const aParis = (d: Date) => horloge.format(d).replace(' ', 'T')

export const veille = (jour: string) => new Date(Date.parse(jour) - 86_400_000).toISOString().slice(0, 10)

/** Prix en euros affiché à ce moment. Le fichier du jour ne garde que le dernier prix : s'il est plus récent, celui de la veille. */
export function prixAffiche(id: string, moment: Date, jour: Prix | null, avant: Prix | null): number | null {
  const duJour = jour?.[id]
  const choisi = duJour && duJour[1] <= aParis(moment) ? duJour : avant?.[id] ?? duJour
  return choisi?.[0] ? choisi[0] / 1000 : null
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
