// Lecture de l'API de Rétro (retro/api.py), toujours à la même adresse que le site.
import { parJour } from './kilometrage'
import { reconstituer, type Parcours } from './trajets'
import type { EtatVehicule, PointKilometrage, Releve, Vehicule } from './types'

/** « connexion » : l'API répond, mais aucun compte My Renault n'a encore été connecté. « api » : elle ne répond pas correctement. */
export type CauseErreur = 'api' | 'connexion'

export class ErreurApi extends Error {
  readonly cause: CauseErreur
  constructor(cause: CauseErreur) {
    super(`Lecture impossible (${cause})`)
    this.cause = cause
  }
}

const DELAI_MS = 10_000
/** Période dans laquelle on cherche les derniers trajets */
const JOURS_TRAJETS = 30

export async function lire<T>(chemin: string, signal: AbortSignal): Promise<T> {
  let reponse: Response
  try {
    reponse = await fetch(`/api${chemin}`, { signal: AbortSignal.any([signal, AbortSignal.timeout(DELAI_MS)]) })
    if (reponse.ok) return await reponse.json() as T
  } catch {
    throw new ErreurApi('api')
  }
  throw new ErreurApi(reponse.status === 503 ? 'connexion' : 'api')
}

interface VehiculeApi { id: number; modele: string | null; connecte: boolean }

interface PositionApi { latitude: number; longitude: number; transmiseLe: string | null }

interface EtatApi {
  releveLe: string
  kilometrage: number | null
  autonomieKm: number | null
  carburantL: number | null
  position: PositionApi | null
}

interface PalierApi { kilometrage: number; depuis: string; jusqua: string }

interface ReleveApi { depuis: string; jusqua: string; kilometrage: number | null; position: PositionApi | null }

const lirePosition = (p: PositionApi | null): Releve['position'] => p && {
  coordonnees: [p.longitude, p.latitude],
  transmiseLe: p.transmiseLe ? new Date(p.transmiseLe) : null,
}

export async function chargerVehicules(_cle: string, signal: AbortSignal): Promise<Vehicule[]> {
  const vehicules = await lire<VehiculeApi[]>('/vehicules', signal)
  return vehicules.map((v) => ({ ...v, modele: v.modele ?? `Voiture ${v.id}` }))
}

export interface Fiche extends Parcours {
  /** null si le véhicule n'a aucun relevé */
  etat: EtatVehicule | null
  historique: PointKilometrage[]
}

export async function chargerFiche(vehiculeId: number, signal: AbortSignal): Promise<Fiche> {
  const depuis = new Date(Date.now() - JOURS_TRAJETS * 86_400_000)
  const [etat, paliers, releves] = await Promise.all([
    lire<EtatApi | null>(`/vehicules/${vehiculeId}/etat`, signal),
    lire<PalierApi[]>(`/vehicules/${vehiculeId}/kilometrage`, signal),
    chargerReleves(vehiculeId, depuis, signal),
  ])
  return {
    etat: etat && {
      ...etat,
      releveLe: new Date(etat.releveLe),
      position: lirePosition(etat.position),
    },
    historique: parJour(paliers.map((p) => ({ ...p, depuis: new Date(p.depuis), jusqua: new Date(p.jusqua) }))),
    ...reconstituer(releves),
  }
}

/** Relevés depuis une date, du plus ancien au plus récent, pour y détecter les trajets (trajets.ts). */
async function chargerReleves(vehiculeId: number, depuis: Date, signal: AbortSignal): Promise<Releve[]> {
  const releves = await lire<ReleveApi[]>(`/vehicules/${vehiculeId}/releves?depuis=${depuis.toISOString()}`, signal)
  return releves.map((r) => ({
    depuis: new Date(r.depuis), jusqua: new Date(r.jusqua), kilometrage: r.kilometrage, position: lirePosition(r.position),
  }))
}
