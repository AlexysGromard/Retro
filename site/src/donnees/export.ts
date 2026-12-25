// Export des relevés et des trajets (EF-46). Les fichiers sont écrits ici : le serveur ne sait pas lire les positions.
import { lireCompte, Refus } from './acces'
import { chargerVehicules, laisserLaMain, lireTousLesReleves } from './api'
import { reconstituer } from './trajets'
import type { Coordonnees, ReleveComplet, Trajet } from './types'

export interface VoitureExportee {
  nom: string
  /** Du plus ancien au plus récent */
  releves: ReleveComplet[]
}

export interface Fichiers { releves: Blob; trajets: Blob; json: Blob }

/**
 * Lit tout l'historique du compte. `compte` est celui affiché : la passkey, ou un autre onglet, a pu en ouvrir un autre.
 * `surLecture` reçoit le nombre de relevés déjà lus. `fermees` : positions que ce navigateur n'a pas pu ouvrir.
 */
export async function preparerExport(compte: string, signal: AbortSignal, surLecture: (releves: number) => void) {
  const verifierCompte = async () => {
    if ((await lireCompte('', signal)).identifiant !== compte) {
      throw new Refus('Votre passkey, ou un autre onglet, a ouvert un autre compte. Rien n\'a été préparé.')
    }
  }
  await verifierCompte()
  const voitures: VoitureExportee[] = [], noms = new Map<string, number>()
  let lus = 0
  for (const { id, modele } of await chargerVehicules('', signal)) {
    const rang = (noms.get(modele) ?? 0) + 1
    noms.set(modele, rang)
    const releves = await lireTousLesReleves(id, signal, (nombre) => surLecture(lus += nombre))
    voitures.push({ nom: rang > 1 ? `${modele} (${rang})` : modele, releves })
  }
  await verifierCompte()
  return { voitures, fermees: voitures.flatMap((v) => v.releves).filter((r) => r.positionFermee).length }
}

const deux = (n: number) => String(n).padStart(2, '0')

/** Date à l'heure de cet appareil, comme sur le site, avec son décalage : « +01:00 » */
function dater(d: Date) {
  const decalage = -d.getTimezoneOffset()
  const absolu = Math.abs(decalage)
  return {
    jour: `${d.getFullYear()}-${deux(d.getMonth() + 1)}-${deux(d.getDate())}`,
    heure: `${deux(d.getHours())}:${deux(d.getMinutes())}:${deux(d.getSeconds())}`,
    decalage: `${decalage < 0 ? '-' : '+'}${deux(Math.floor(absolu / 60))}:${deux(absolu % 60)}`,
  }
}

function iso(d: Date): string {
  const { jour, heure, decalage } = dater(d)
  return `${jour}T${heure}${decalage}`
}

// CSV pour un tableur en français : points-virgules, virgule décimale et dates que le tableur reconnaît

const decimales = new Intl.NumberFormat('fr-FR', { useGrouping: false, maximumFractionDigits: 6 })

const nombre = (n: number | null) => (n === null ? '' : decimales.format(n))
const ouiNon = (vrai: boolean) => (vrai ? 'oui' : 'non')
/** Deux colonnes : un tableur ne reconnaît pas une date suivie de son fuseau */
function dateEtFuseau(d: Date | null): string[] {
  if (!d) return ['', '']
  const { jour, heure, decalage } = dater(d)
  return [`${jour} ${heure}`, `UTC${decalage}`]
}
const lieu = (c: Coordonnees | undefined) => (c ? [nombre(c[1]), nombre(c[0])] : ['', ''])

/** Le nom vient de Renault. Un tableur prendrait pour une formule un texte qui commence par l'un de ces signes. */
function texte(brut: string): string {
  const sur = /^[=+\-@\t\r]/.test(brut) ? `'${brut}` : brut
  return /[;"\r\n]/.test(sur) ? `"${sur.replaceAll('"', '""')}"` : sur
}

const COLONNES_RELEVES = [
  'Voiture', 'Début', 'Fuseau du début', 'Fin', 'Fuseau de la fin', 'Kilométrage (km)', 'Autonomie (km)', 'Carburant (L)',
  'Latitude (°)', 'Longitude (°)', 'Position envoyée par la voiture', 'Fuseau de la position',
]
const ligneReleve = (voiture: string, r: ReleveComplet) => [
  voiture, ...dateEtFuseau(r.depuis), ...dateEtFuseau(r.jusqua), nombre(r.kilometrage), nombre(r.autonomieKm), nombre(r.carburantL),
  ...lieu(r.position?.coordonnees), ...dateEtFuseau(r.position?.transmiseLe ?? null),
]

const COLONNES_TRAJETS = [
  'Voiture', 'Départ', 'Fuseau du départ', 'Départ approximatif', 'Arrivée', "Fuseau de l'arrivée", 'Distance (km)',
  'Latitude du départ (°)', 'Longitude du départ (°)', "Latitude de l'arrivée (°)", "Longitude de l'arrivée (°)",
  'Aller-retour', 'Données manquantes', 'Provisoire',
]
const ligneTrajet = (voiture: string, t: Trajet) => [
  voiture, ...dateEtFuseau(t.debut), ouiNon(t.departApproximatif), ...dateEtFuseau(t.fin), nombre(t.distanceKm),
  ...lieu(t.depart), ...lieu(t.arrivee), ouiNon(t.allerRetour), ouiNon(t.coupure), ouiNon(t.provisoire),
]

const enObjet = ([longitude, latitude]: Coordonnees) => ({ latitude, longitude })
const releveJson = ({ depuis, jusqua, kilometrage, autonomieKm, carburantL, position }: ReleveComplet) => ({
  debut: iso(depuis), fin: iso(jusqua), kilometrage, autonomie: autonomieKm, carburant: carburantL,
  position: position && { ...enObjet(position.coordonnees), envoyeeLe: position.transmiseLe && iso(position.transmiseLe) },
})
const trajetJson = (t: Trajet) => ({
  depart: iso(t.debut), departApproximatif: t.departApproximatif, arrivee: iso(t.fin), distanceKm: t.distanceKm,
  lieuDepart: enObjet(t.depart), lieuArrivee: enObjet(t.arrivee),
  allerRetour: t.allerRetour, donneesManquantes: t.coupure, provisoire: t.provisoire,
})

const PAR_PAS = 2000

/** Convertit une longue liste par morceaux : la page reste utilisable entre deux. */
async function convertir<T>(liste: T[], ecrire: (element: T) => string, separateur: string): Promise<string> {
  const morceaux: string[] = []
  for (let i = 0; i < liste.length; i += PAR_PAS) {
    morceaux.push(liste.slice(i, i + PAR_PAS).map(ecrire).join(separateur))
    await laisserLaMain()
  }
  return morceaux.join(separateur)
}

export async function ecrireFichiers(voitures: VoitureExportee[], creeLe: Date): Promise<Fichiers> {
  const releves = [`${COLONNES_RELEVES.join(';')}\r\n`], trajets = [`${COLONNES_TRAJETS.join(';')}\r\n`], json: string[] = []
  for (const { nom, releves: lus } of voitures) {
    const reconstitues = reconstituer(lus).trajets
    const voiture = texte(nom)
    releves.push(await convertir(lus, (r) => `${ligneReleve(voiture, r).join(';')}\r\n`, ''))
    trajets.push(await convertir(reconstitues, (t) => `${ligneTrajet(voiture, t).join(';')}\r\n`, ''))
    json.push(`{"modele":${JSON.stringify(nom)},\n"releves":[\n${await convertir(lus, (r) => JSON.stringify(releveJson(r)), ',\n')}\n],\n`
      + `"trajets":[\n${await convertir(reconstitues, (t) => JSON.stringify(trajetJson(t)), ',\n')}\n]}`)
  }
  const entete = JSON.stringify({
    source: 'Rétro', creeLe: iso(creeLe), fuseauHoraire: Intl.DateTimeFormat().resolvedOptions().timeZone,
    unites: { kilometrage: 'km', autonomie: 'km', distanceKm: 'km', carburant: 'L', latitude: 'degrés (WGS 84)', longitude: 'degrés (WGS 84)' },
  })
  // Sans la marque du début, Excel lit mal les accents
  const csv = (lignes: string[]) => new Blob(['\ufeff', ...lignes], { type: 'text/csv;charset=utf-8' })
  return {
    releves: csv(releves), trajets: csv(trajets),
    json: new Blob([`${entete.slice(0, -1)},\n"voitures":[\n${json.join(',\n')}\n]}\n`], { type: 'application/json' }),
  }
}
