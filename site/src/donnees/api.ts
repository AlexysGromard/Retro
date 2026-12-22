// Lecture de l'API de Rétro (retro/api.py), toujours à la même adresse que le site.
import { parJour } from './kilometrage'
import type { EtatVehicule, PointKilometrage, Vehicule } from './types'

/** « base » : l'API répond, mais le collecteur n'a encore rien enregistré. « api » : elle ne répond pas correctement. */
export type CauseErreur = 'api' | 'base'

export class ErreurApi extends Error {
  readonly cause: CauseErreur
  constructor(cause: CauseErreur) {
    super(`Lecture impossible (${cause})`)
    this.cause = cause
  }
}

const DELAI_MS = 10_000

async function lire<T>(chemin: string, signal: AbortSignal): Promise<T> {
  let reponse: Response
  try {
    reponse = await fetch(`/api${chemin}`, { signal: AbortSignal.any([signal, AbortSignal.timeout(DELAI_MS)]) })
    if (reponse.ok) return await reponse.json() as T
  } catch {
    throw new ErreurApi('api')
  }
  throw new ErreurApi(reponse.status === 503 ? 'base' : 'api')
}

interface VehiculeApi { id: number; modele: string | null; connecte: boolean }

interface EtatApi {
  releveLe: string
  kilometrage: number | null
  autonomieKm: number | null
  carburantL: number | null
  position: { latitude: number; longitude: number; transmiseLe: string | null } | null
}

interface PalierApi { kilometrage: number; depuis: string; jusqua: string }

export async function chargerVehicules(_cle: string, signal: AbortSignal): Promise<Vehicule[]> {
  const vehicules = await lire<VehiculeApi[]>('/vehicules', signal)
  return vehicules.map((v) => ({ ...v, modele: v.modele ?? `Voiture ${v.id}` }))
}

export interface Fiche {
  /** null si le véhicule n'a aucun relevé */
  etat: EtatVehicule | null
  historique: PointKilometrage[]
}

export async function chargerFiche(vehiculeId: number, signal: AbortSignal): Promise<Fiche> {
  const [etat, paliers] = await Promise.all([
    lire<EtatApi | null>(`/vehicules/${vehiculeId}/etat`, signal),
    lire<PalierApi[]>(`/vehicules/${vehiculeId}/kilometrage`, signal),
  ])
  return {
    etat: etat && {
      ...etat,
      releveLe: new Date(etat.releveLe),
      position: etat.position && {
        coordonnees: [etat.position.longitude, etat.position.latitude],
        transmiseLe: etat.position.transmiseLe ? new Date(etat.position.transmiseLe) : null,
      },
    },
    historique: parJour(paliers.map((p) => ({ ...p, depuis: new Date(p.depuis), jusqua: new Date(p.jusqua) }))),
  }
}
