// Lecture de l'API de Rétro (retro/api.py), toujours à la même adresse que le site.
import { cleGardee, dechiffrer } from './cle'
import { parJour } from './kilometrage'
import { reconstituer, type Parcours } from './trajets'
import type { EtatVehicule, PointKilometrage, Releve, Vehicule } from './types'

/** L'API ne répond pas, ou pas correctement. */
export class ErreurApi extends Error {}

const DELAI_MS = 10_000
/** Période dans laquelle on cherche les derniers trajets */
const JOURS_TRAJETS = 30

export async function lire<T>(chemin: string, signal: AbortSignal): Promise<T> {
  let reponse: Response
  try {
    reponse = await fetch(`/api${chemin}`, { signal: AbortSignal.any([signal, AbortSignal.timeout(DELAI_MS)]) })
    if (reponse.ok) return await reponse.json() as T
  } catch {
    throw new ErreurApi()
  }
  throw new ErreurApi()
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

export interface Fiche extends Parcours {
  /** null si le véhicule n'a aucun relevé */
  etat: EtatVehicule | null
  historique: PointKilometrage[]
  /** La voiture a transmis sa position, mais ce navigateur n'a pas la clé qui l'ouvre */
  positionFermee: boolean
}

export async function chargerFiche(vehiculeId: number, signal: AbortSignal): Promise<Fiche> {
  const depuis = new Date(Date.now() - JOURS_TRAJETS * 86_400_000)
  const [etat, paliers, releves] = await Promise.all([
    lire<EtatApi | null>(`/vehicules/${vehiculeId}/etat`, signal),
    lire<PalierApi[]>(`/vehicules/${vehiculeId}/kilometrage`, signal),
    lire<ReleveApi[]>(`/vehicules/${vehiculeId}/releves?depuis=${depuis.toISOString()}`, signal),
  ])
  const lirePosition = await lecteurDePositions(vehiculeId)
  const position = await lirePosition(etat?.position ?? null)
  return {
    etat: etat && { ...etat, releveLe: new Date(etat.releveLe), position },
    positionFermee: Boolean(etat?.position) && !position,
    historique: parJour(paliers.map((p) => ({ ...p, depuis: new Date(p.depuis), jusqua: new Date(p.jusqua) }))),
    ...reconstituer(await Promise.all(releves.map(async (r): Promise<Releve> => ({
      depuis: new Date(r.depuis), jusqua: new Date(r.jusqua), kilometrage: r.kilometrage, position: await lirePosition(r.position),
    })))),
  }
}
