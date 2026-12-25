// Pleins de la voiture (EF-24 et EF-25). La station est cherchée ici, dans les prix de toute la France : le serveur ne sait
// pas laquelle, puisqu'il ne peut pas lire les positions.
import { envoyer } from './acces'
import { ErreurApi, lire, lireReleves } from './api'
import { cleGardee, fermerCorrection, ouvrirCorrection } from './cle'
import {
  aParis, arretDuPlein, depense, detecterPleins, lireCorrection, litresAjoutes, prixAffiche, trouverStation, veille,
  type Carburant, type Correction, type Depense, type Niveau, type Plein, type Prix, type Station, type Stations,
} from './pleins'

interface ReservoirApi {
  carburant: Carburant | null
  niveaux: (Omit<Niveau, 'depuis' | 'jusqua'> & { depuis: string; jusqua: string })[]
  corrections: { vuLe: string; chiffree: string }[]
}

export interface Reservoir {
  /** null tant que l'utilisateur ne l'a pas dit */
  carburant: Carburant | null
  niveaux: Niveau[]
  /** Du plus ancien au plus récent */
  pleins: Plein[]
  corrections: Map<number, Correction>
  /** Faux si ce navigateur n'a pas la clé des positions, qui ferme aussi les corrections */
  corrigeable: boolean
}

export async function chargerReservoir(vehiculeId: number, signal: AbortSignal): Promise<Reservoir> {
  const [recu, cle] = await Promise.all([lire<ReservoirApi>(`/vehicules/${vehiculeId}/reservoir`, signal), cleGardee()])
  const niveaux = recu.niveaux.map((n) => ({ ...n, depuis: new Date(n.depuis), jusqua: new Date(n.jusqua) }))
  const corrections = new Map<number, Correction>()
  if (cle) {
    await Promise.all(recu.corrections.map(async ({ vuLe, chiffree }) => {
      const date = new Date(vuLe)
      corrections.set(date.getTime(), lireCorrection(await ouvrirCorrection(chiffree, vehiculeId, date, cle)))
    }))
  }
  return { carburant: recu.carburant, niveaux, pleins: detecterPleins(niveaux), corrections, corrigeable: Boolean(cle) }
}

const SUITE_MS = 30 * 60_000

/** Fichiers déjà lus : ils sont publics, et ne changent plus, sauf ceux que l'API dit provisoires */
const lus = new Map<string, Promise<Fichier<unknown>>>()
interface Fichier<T> { contenu: T; provisoire: boolean }

async function demander<T>(chemin: string): Promise<Fichier<T>> {
  let provisoire = false
  const contenu = await lire<T>(chemin, new AbortController().signal, (entetes) => { provisoire = entetes.has('X-Provisoire') })
  return { contenu, provisoire }
}

/** null si Rétro n'a pas (encore) ce fichier */
async function lireUneFois<T>(chemin: string): Promise<Fichier<T> | null> {
  // Sans le signal de l'appelant : un autre plein attend peut-être la même réponse
  const demande = lus.get(chemin) as Promise<Fichier<T>> | undefined ?? demander<T>(chemin)
  lus.set(chemin, demande)
  try {
    const fichier = await demande
    if (fichier.provisoire) lus.delete(chemin)
    return fichier
  } catch (erreur) {
    lus.delete(chemin)
    if (erreur instanceof ErreurApi && erreur.statut === 404) return null
    throw erreur
  }
}

const lirePrix = (jour: string, carburant: Carburant) => lireUneFois<Prix>(`/prix/${jour}/${carburant}`)

export interface PleinComplet extends Depense {
  plein: Plein
  /** Arrivée à la station ou, si on ne la connaît pas, relevé qui a montré la hausse */
  le: Date
  station: Station | null
  /** Faux si Rétro n'a pas les prix de ce jour-là : il ne sait donc pas non plus quelles stations vendaient ce carburant */
  prixConnus: boolean
  /** Faux tant que les prix de ce jour-là manquent ou peuvent changer */
  prixDefinitifs: boolean
  /** De quoi préciser la station */
  proches: Station[]
  correction: Correction
}

export async function completer(vehiculeId: number, plein: Plein, { carburant, corrections }: Reservoir, signal: AbortSignal): Promise<PleinComplet> {
  const correction = corrections.get(plein.vuLe.getTime()) ?? {}
  const litres = litresAjoutes(plein)
  // Jusqu'au relevé suivant : la position arrive parfois après la jauge
  const releves = await lireReleves(vehiculeId, plein.avant.depuis, new Date(plein.vuLe.getTime() + SUITE_MS), signal)
  const le = arretDuPlein(plein, releves)?.arriveeLe ?? plein.vuLe
  const sans = { plein, le, station: null, prixConnus: false, prixDefinitifs: false, proches: [], correction, ...depense(litres, null, correction) }
  if (!carburant) return sans

  const jour = aParis(le).slice(0, 10)
  const [fichierStations, fichierJour, fichierVeille] = await Promise.all([
    lireUneFois<Stations>('/prix/stations'), lirePrix(jour, carburant), lirePrix(veille(jour), carburant),
  ])
  if (!fichierStations) return sans
  const stations = fichierStations.contenu, duJour = fichierJour?.contenu ?? null, deLaVeille = fichierVeille?.contenu ?? null
  // Une station qui n'a plus ce carburant le soir manque au fichier du jour : celui de la veille la connaît encore
  const lieu = trouverStation(plein, releves, stations, { ...deLaVeille, ...duJour })
  let { station } = lieu
  if (correction.station !== undefined) {
    const [, , adresse, ville] = stations[correction.station] ?? []
    station = adresse === undefined ? null : { id: correction.station, adresse, ville, metres: 0 }
  }
  const affiche = station && prixAffiche(station.id, le, duJour, deLaVeille)
  return { ...sans, station, prixConnus: Boolean(duJour ?? deLaVeille), prixDefinitifs: fichierJour?.provisoire === false, proches: lieu.proches, ...depense(litres, affiche, correction) }
}

/** La source garde les prix 30 jours : au-delà, ceux qui manquent ne viendront plus */
const PRIX_DISPONIBLES_MS = 30 * 86_400_000

/** Rétro n'a pas encore tous les prix de ce jour-là : il faudra relire ce plein. */
export const attendSesPrix = ({ le, prixDefinitifs }: PleinComplet, { carburant }: Reservoir, maintenant: Date) =>
  carburant !== null && !prixDefinitifs && maintenant.getTime() - le.getTime() < PRIX_DISPONIBLES_MS

export async function choisirCarburant(vehiculeId: number, carburant: Carburant): Promise<void> {
  await envoyer('PUT', `/vehicules/${vehiculeId}/carburant`, { carburant })
}

/** Une correction vide rend les estimations. */
export async function corriger(vehiculeId: number, vuLe: Date, correction: Correction): Promise<void> {
  const vide = Object.values(correction).every((valeur) => valeur === undefined)
  const cle = await cleGardee()
  if (!cle && !vide) throw new Error('Clé des positions absente')
  const chiffree = vide || !cle ? null : await fermerCorrection(correction, vehiculeId, vuLe, cle)
  await envoyer('PUT', `/vehicules/${vehiculeId}/pleins`, { vuLe: vuLe.toISOString(), chiffree })
}
