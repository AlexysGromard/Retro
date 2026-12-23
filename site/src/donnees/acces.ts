// Compte Rétro : inscription et connexion par passkey, sans mot de passe (retro/acces.py).
import { startAuthentication, startRegistration, WebAuthnAbortService } from '@simplewebauthn/browser'
import { lire } from './api'

export interface Acces {
  connecte: boolean
  /** Faux dès qu'un compte existe : il n'y en a qu'un pour l'instant */
  inscriptionOuverte: boolean
}

export type Action = 'inscription' | 'connexion'

/** Refus de l'API, avec une explication à montrer à l'utilisateur. */
class Refus extends Error {}
class ApiInjoignable extends Error {}

const DELAI_MS = 10_000

async function envoyer(methode: 'POST' | 'DELETE', chemin: string, corps?: unknown): Promise<Response> {
  let reponse: Response
  try {
    reponse = await fetch(`/api${chemin}`, {
      method: methode,
      headers: corps === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: corps === undefined ? undefined : JSON.stringify(corps),
      signal: AbortSignal.timeout(DELAI_MS),
    })
  } catch {
    throw new ApiInjoignable()
  }
  if (reponse.ok) return reponse
  const detail: unknown = await reponse.json().then((r) => r.detail, () => undefined)
  throw typeof detail === 'string' ? new Refus(detail) : new ApiInjoignable()
}

export const lireAcces = (_cle: string, signal: AbortSignal) => lire<Acces>('/session', signal)

/**
 * Demande la passkey à l'appareil, qui la déverrouille par empreinte, visage ou code.
 * `annulation` ferme la fenêtre de l'appareil, qui peut rester bloquée dans Safari.
 */
export async function ouvrirSession(action: Action, annulation: AbortSignal): Promise<void> {
  const optionsJSON = await (await envoyer('POST', `/${action}/options`)).json()
  annulation.throwIfAborted()
  annulation.addEventListener('abort', () => WebAuthnAbortService.cancelCeremony())
  const passkey = action === 'inscription' ? await startRegistration({ optionsJSON }) : await startAuthentication({ optionsJSON })
  annulation.throwIfAborted()
  await envoyer('POST', `/${action}`, passkey)
}

export async function seDeconnecter(): Promise<void> {
  await envoyer('DELETE', '/session')
}

/** Ce qu'il faut dire après un échec. */
export function expliquer(erreur: unknown, action: Action): string {
  if (erreur instanceof Refus) return erreur.message
  if (erreur instanceof ApiInjoignable) return 'Rétro ne répond pas. Vérifiez qu\'il est lancé, puis réessayez.'
  // Annulation, délai dépassé ou aucune passkey : le navigateur ne dit volontairement pas laquelle
  if (erreur instanceof Error && erreur.name === 'NotAllowedError') {
    return action === 'inscription' ? 'Aucun compte n\'a été créé. Vous pouvez réessayer.' : 'La connexion n\'a pas abouti. Vous pouvez réessayer.'
  }
  return 'Ce navigateur ou cet appareil n\'a pas pu utiliser de passkey. Essayez avec un autre.'
}
