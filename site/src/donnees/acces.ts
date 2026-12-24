// Compte Rétro : passkeys et codes de récupération, sans mot de passe (retro/acces.py).
import { startAuthentication, startRegistration, WebAuthnAbortService } from '@simplewebauthn/browser'
import { ErreurApi, lire } from './api'
import { nouveauxCodes, prouver } from './codes'

export interface Acces {
  connecte: boolean
  /** Connecté, mais sans code encore valable et mis en lieu sûr */
  sansCodes: boolean
  /** Connexion à My Renault de ce compte, null s'il n'y en a jamais eu */
  renault: StatutRenault | null
}

/** « a_valider » : Renault attend quelque chose de l'utilisateur, sur son propre site */
export type StatutRenault = 'active' | 'a_reconnecter' | 'a_valider'

export interface Passkey {
  id: number
  nom: string
  creeeLe: string
  /** null si elle n'a pas encore servi à se connecter */
  utiliseeLe: string | null
  /** Celle qui a ouvert cette session : elle ne peut pas être supprimée */
  actuelle: boolean
}

export interface Compte {
  identifiant: string
  /** La passkey a été vérifiée il y a peu : le compte peut être modifié */
  confirme: boolean
  passkeys: Passkey[]
  codesRestants: number
  /** L'utilisateur a dit avoir mis ses codes en lieu sûr */
  codesGardes: boolean
}

/** Codes à montrer une seule fois */
export interface CodesCrees { identifiant: string; codes: string[] }

/** Raisons de demander une passkey, avec leur adresse dans l'API */
const ADRESSES = { inscription: '/inscription', connexion: '/connexion', ajout: '/passkeys', recuperation: '/recuperation' }
export type Action = keyof typeof ADRESSES
/** « modification » : aucune passkey n'est demandée à l'appareil */
export type Demande = Action | 'modification'

/** Échec dont le message explique à l'utilisateur ce qui se passe. Il vient le plus souvent de l'API. */
class Refus extends Error {}
class ApiInjoignable extends Error {}

const DELAI_MS = 10_000

export async function envoyer(methode: 'POST' | 'PUT' | 'PATCH' | 'DELETE', chemin: string, corps?: unknown, delai = DELAI_MS): Promise<Response> {
  let reponse: Response
  try {
    reponse = await fetch(`/api${chemin}`, {
      method: methode,
      headers: corps === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: corps === undefined ? undefined : JSON.stringify(corps),
      signal: AbortSignal.timeout(delai),
    })
  } catch {
    throw new ApiInjoignable()
  }
  if (reponse.ok) return reponse
  const detail: unknown = await reponse.json().then((r) => r.detail, () => undefined)
  throw typeof detail === 'string' ? new Refus(detail) : new ApiInjoignable()
}

export const lireAcces = (_cle: string, signal: AbortSignal) => lire<Acces>('/session', signal)
export const lireCompte = (_cle: string, signal: AbortSignal) => lire<Compte>('/compte', signal)

/**
 * Fait créer une passkey à l'appareil, ou lui en demande une : il la déverrouille par empreinte, visage ou code.
 * `annulation` ferme la fenêtre de l'appareil, qui peut rester bloquée dans Safari.
 * `corps` accompagne la demande : la preuve d'un code de récupération.
 */
export async function demanderPasskey(action: Action, annulation: AbortSignal, corps?: unknown): Promise<void> {
  const adresse = ADRESSES[action]
  const optionsJSON = await (await envoyer('POST', `${adresse}/options`, corps)).json()
  annulation.throwIfAborted()
  annulation.addEventListener('abort', () => WebAuthnAbortService.cancelCeremony())
  const passkey = action === 'connexion' ? await startAuthentication({ optionsJSON }) : await startRegistration({ optionsJSON })
  annulation.throwIfAborted()
  try {
    await envoyer('POST', adresse, passkey)
  } catch (e) {
    // La réponse a pu se perdre après la création du compte : réessayer en créerait un second, vide
    if (e instanceof ApiInjoignable && action === 'inscription') {
      throw new Refus('Rétro n\'a pas répondu. Votre compte est peut-être créé : choisissez « J\'ai déjà un compte » et connectez-vous avant d\'en créer un autre.')
    }
    throw e
  }
}

/** Échange un code de récupération contre une nouvelle passkey. Seule la preuve du code est envoyée. */
export const recupererCompte = async (code: string, annulation: AbortSignal) =>
  demanderPasskey('recuperation', annulation, { preuve: await prouver(code) })

/** Crée des codes de récupération, qui annulent les précédents. */
export async function creerCodes(): Promise<CodesCrees> {
  const { identifiant } = await lireCompte('', new AbortController().signal)
  const codes = nouveauxCodes()
  try {
    await envoyer('PUT', '/codes', { preuves: await Promise.all(codes.map(prouver)) })
  } catch (e) {
    // La réponse a pu se perdre après l'enregistrement
    if (e instanceof ApiInjoignable) {
      throw new Refus('Rétro n\'a pas répondu. Vos codes précédents ne marchent peut-être plus : recommencez pour en avoir de nouveaux.')
    }
    throw e
  }
  return { identifiant, codes }
}

/**
 * L'utilisateur a mis ces codes en lieu sûr : le site ne lui rappelle plus d'en créer.
 * L'API refuse s'ils ont été remplacés entre-temps, depuis un autre onglet par exemple.
 */
export async function garderCodes([code]: string[]): Promise<void> {
  await envoyer('POST', '/codes/gardes', { preuve: await prouver(code) })
}

export async function renommerPasskey(id: number, nom: string): Promise<void> {
  await envoyer('PATCH', `/passkeys/${id}`, { nom })
}

export async function supprimerPasskey(id: number): Promise<void> {
  await envoyer('DELETE', `/passkeys/${id}`)
}

/** Efface le compte et toutes ses données, sans retour possible. Refusé si la passkey a ouvert un autre compte que `compte`. */
export async function supprimerCompte(compte: string, fermerSessions: boolean): Promise<void> {
  await envoyer('POST', '/compte/suppression', { compte, fermerSessions })
}

export async function seDeconnecter(): Promise<void> {
  await envoyer('DELETE', '/session')
}

/** Annulation, délai dépassé ou aucune passkey : le navigateur ne dit volontairement pas laquelle */
const SANS_SUITE: Record<Action, string> = {
  inscription: 'Aucun compte n\'a été créé. Vous pouvez réessayer.',
  connexion: 'La connexion n\'a pas abouti. Vous pouvez réessayer.',
  ajout: 'Aucune passkey n\'a été ajoutée. Vous pouvez réessayer.',
  recuperation: 'Aucune passkey n\'a été créée. Votre code est toujours valable, vous pouvez réessayer.',
}

/** Ce qu'il faut dire après un échec. */
export function expliquer(erreur: unknown, demande: Demande): string {
  if (erreur instanceof Refus) return erreur.message
  if (erreur instanceof ApiInjoignable || erreur instanceof ErreurApi) return 'Rétro ne répond pas. Vérifiez qu\'il est lancé, puis réessayez.'
  const nom = erreur instanceof Error ? erreur.name : ''
  if (nom === 'NotAllowedError' && demande !== 'modification') return SANS_SUITE[demande]
  if (nom === 'InvalidStateError') {
    return demande === 'recuperation'
      ? 'Cet appareil a déjà une passkey de votre compte. Revenez en arrière et connectez-vous.'
      : 'Cet appareil a déjà une passkey de votre compte.'
  }
  return 'Ce navigateur ou cet appareil n\'a pas pu utiliser de passkey. Essayez avec un autre.'
}
