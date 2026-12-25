// Lecture de l'API de Rétro (retro/api.py), toujours à la même adresse que le site.
import { cleGardee, dechiffrer } from './cle'
import { minuit, parJour } from './kilometrage'
import { reconstituer, type Parcours } from './trajets'
import type { EtatVehicule, PointKilometrage, Releve, Trajet, Vehicule } from './types'

/** L'API ne répond pas, ou pas correctement. */
export class ErreurApi extends Error {
  /** Absent si aucune réponse n'est arrivée */
  readonly statut?: number
  constructor(statut?: number) {
    super()
    this.statut = statut
  }
}

const DELAI_MS = 10_000
/** Derniers trajets, relus chaque minute. Les plus anciens ne changent plus : ils sont lus une fois, à la demande. */
const JOURS_TRAJETS = 30
/** Trajets anciens lus à la fois */
const JOURS_PAR_LOT = 31
/** Relevés lus avant et après une période, pour ne pas couper le trajet qui la touche */
const JOURS_DE_MARGE = 1

export async function lire<T>(chemin: string, signal: AbortSignal, surEntetes?: (entetes: Headers) => void): Promise<T> {
  let reponse: Response
  try {
    reponse = await fetch(`/api${chemin}`, { signal: AbortSignal.any([signal, AbortSignal.timeout(DELAI_MS)]) })
    if (reponse.ok) {
      surEntetes?.(reponse.headers)
      return await reponse.json() as T
    }
  } catch {
    throw new ErreurApi()
  }
  throw new ErreurApi(reponse.status)
}

interface VehiculeApi { id: number; modele: string | null; connecte: boolean; image: boolean }

interface PositionApi { chiffree: string; transmiseLe: string | null }

interface EtatApi {
  releveLe: string
  kilometrage: number | null
  autonomieKm: number | null
  carburantL: number | null
  position: PositionApi | null
}

interface PalierApi { kilometrage: number; depuis: string; jusqua: string }

interface ReleveApi { depuis: string; jusqua: string; kilometrage: number | null; position: PositionApi | null }

/** Déchiffre les positions de cette voiture. Sans la clé, ou si l'une ne s'ouvre pas, elle vaut null. */
async function lecteurDePositions(vehiculeId: number) {
  const cle = await cleGardee()
  return async (p: PositionApi | null): Promise<Releve['position']> => {
    const coordonnees = p && cle ? await dechiffrer(p.chiffree, vehiculeId, cle) : null
    return coordonnees && { coordonnees, transmiseLe: p?.transmiseLe ? new Date(p.transmiseLe) : null }
  }
}

export async function chargerVehicules(_cle: string, signal: AbortSignal): Promise<Vehicule[]> {
  const vehicules = await lire<VehiculeApi[]>('/vehicules', signal)
  return vehicules.map((v) => ({ ...v, modele: v.modele ?? `Voiture ${v.id}` }))
}

export const adresseImage = (vehiculeId: number) => `/api/vehicules/${vehiculeId}/image`

/** Relevés du plus ancien au plus récent, avec le dernier état connu avant `depuis` et le premier après `jusqua`. */
export async function lireReleves(vehiculeId: number, depuis: Date, jusqua: Date | null, signal: AbortSignal): Promise<Releve[]> {
  const fin = jusqua ? `&jusqua=${jusqua.toISOString()}` : ''
  const [releves, lirePosition] = await Promise.all([
    lire<ReleveApi[]>(`/vehicules/${vehiculeId}/releves?depuis=${depuis.toISOString()}${fin}`, signal), lecteurDePositions(vehiculeId),
  ])
  return Promise.all(releves.map(async (r) => ({
    depuis: new Date(r.depuis), jusqua: new Date(r.jusqua), kilometrage: r.kilometrage, position: await lirePosition(r.position),
  })))
}

export interface Fiche extends Parcours {
  /** `trajets` contient tous ceux qui sont arrivés depuis cette date. Voir chargerAnciens() pour les autres. */
  trajetsDepuis: Date
  /** null si le véhicule n'a aucun relevé */
  etat: EtatVehicule | null
  historique: PointKilometrage[]
  /** La voiture a transmis sa position, mais ce navigateur n'a pas la clé qui l'ouvre */
  positionFermee: boolean
}

export async function chargerFiche(vehiculeId: number, signal: AbortSignal): Promise<Fiche> {
  const trajetsDepuis = minuit(new Date(), -JOURS_TRAJETS)
  const [etat, paliers, releves] = await Promise.all([
    lire<EtatApi | null>(`/vehicules/${vehiculeId}/etat`, signal),
    lire<PalierApi[]>(`/vehicules/${vehiculeId}/kilometrage`, signal),
    lireReleves(vehiculeId, minuit(trajetsDepuis, -JOURS_DE_MARGE), null, signal),
  ])
  const position = await (await lecteurDePositions(vehiculeId))(etat?.position ?? null)
  return {
    etat: etat && { ...etat, releveLe: new Date(etat.releveLe), position },
    positionFermee: Boolean(etat?.position) && !position,
    historique: parJour(paliers.map((p) => ({ ...p, depuis: new Date(p.depuis), jusqua: new Date(p.jusqua) }))),
    trajetsDepuis,
    ...reconstituer(releves),
  }
}

/**
 * Trajets arrivés de `debut` (compris) à `fin` (non compris), à minuit, lus par lots en remontant le temps.
 * Chaque étape donne tous les trajets trouvés jusque-là, du plus ancien au plus récent.
 */
export async function* chargerAnciens(vehiculeId: number, debut: Date, fin: Date, signal: AbortSignal): AsyncGenerator<Trajet[]> {
  const releves = new Map<string, Releve>()
  let jusqua = minuit(fin, JOURS_DE_MARGE)
  for (let lot = fin; lot > debut;) {
    const avant = minuit(lot, -JOURS_PAR_LOT)
    lot = avant > debut ? avant : debut
    const depuis = minuit(lot, -JOURS_DE_MARGE)
    const lus = await lireReleves(vehiculeId, depuis, jusqua, signal)
    // Les relevés qui entourent un lot sont aussi dans le lot voisin
    for (const r of lus) releves.set([r.depuis.getTime(), r.kilometrage, r.position?.coordonnees, r.position?.transmiseLe?.getTime()].join(), r)
    jusqua = depuis
    // Un trajet peut toucher deux lots : tout est reconstitué ensemble
    const ordonnes = [...releves.values()].sort((a, b) => a.depuis.getTime() - b.depuis.getTime())
    yield reconstituer(ordonnes).trajets.filter((t) => t.fin >= lot && t.fin < fin)
  }
}
