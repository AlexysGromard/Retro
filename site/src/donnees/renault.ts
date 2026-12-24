// Connexion à My Renault (retro/connexion.py). Le mot de passe ne fait que passer : rien n'est gardé dans le navigateur.
import { envoyer, type StatutRenault } from './acces'
import { lire } from './api'

export interface VoitureRenault {
  id: number
  modele: string | null
  /** Choisie par l'utilisateur : les autres ne sont pas relevées. null s'il n'a encore rien choisi. */
  suivi: boolean | null
  /** null si on ne sait pas encore */
  transmet: boolean | null
}

export interface EtatRenault {
  /** Identifiant du compte Rétro */
  compte: string
  /** La passkey a été vérifiée il y a peu */
  confirme: boolean
  /** false si la collecte n'a jamais tourné : l'accès ne pourrait pas être chiffré */
  pret: boolean
  statut: StatutRenault | null
  /** Les voitures du compte ont été cherchées */
  listee: boolean
  /** Connexion en cours : adresses e-mail masquées où recevoir le code, sinon null */
  adresses: string[] | null
  /** Rang de celle à qui le code a été envoyé */
  adresse: number | null
  vehicules: VoitureRenault[]
}

/** Un peu plus que ce que l'API laisse à Renault pour répondre */
const DELAI_RENAULT_MS = 60_000

export const lireRenault = (_cle: string, signal: AbortSignal) => lire<EtatRenault>('/renault', signal)

/** La clé de chiffrement au premier lancement, puis les voitures après une connexion, arrivent en quelques secondes. */
export const attendLaCollecte = (etat: EtatRenault) => !etat.pret || (etat.statut === 'active' && !etat.listee)

export async function connecterRenault(identifiant: string, motDePasse: string): Promise<void> {
  await envoyer('POST', '/renault/connexion', { identifiant, motDePasse }, DELAI_RENAULT_MS)
}

export async function demanderCode(numero: number): Promise<void> {
  await envoyer('POST', '/renault/adresse', { numero }, DELAI_RENAULT_MS)
}

export async function donnerCode(code: string): Promise<void> {
  // Un code copié depuis un e-mail peut contenir des espaces
  await envoyer('POST', '/renault/code', { code: code.replace(/\s/g, '') }, DELAI_RENAULT_MS)
}

export async function abandonnerConnexion(): Promise<void> {
  await envoyer('DELETE', '/renault/connexion')
}

/** Arrête les relevés et efface l'accès enregistré. L'historique reste. Refusé si la passkey a ouvert un autre compte que `compte`. */
export async function deconnecterRenault(compte: string, fermerSessions: boolean): Promise<void> {
  await envoyer('POST', '/renault/deconnexion', { compte, fermerSessions })
}

/** Refusé si la passkey a ouvert un autre compte que `compte`. */
export async function choisirVoitures(compte: string, vehicules: number[]): Promise<void> {
  await envoyer('PUT', '/renault/suivis', { compte, vehicules })
}

export const jamaisChoisi = (vehicules: VoitureRenault[]) => vehicules.every((v) => v.suivi === null)

/** Voitures cochées à l'ouverture : celles déjà suivies ou, la première fois, toutes celles qui transmettent. */
export function cocheesAuDepart(vehicules: VoitureRenault[]): number[] {
  const premiereFois = jamaisChoisi(vehicules)
  return vehicules.filter((v) => (premiereFois ? v.transmet !== false : v.suivi)).map((v) => v.id)
}

export const A_VALIDER = 'Connectez-vous sur le site ou l\'application My Renault et faites ce qui est demandé : les relevés commenceront ou reprendront dans l\'heure.'
