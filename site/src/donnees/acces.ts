// Compte Rétro : passkeys et codes de récupération, sans mot de passe (retro/acces.py).
import { startAuthentication, startRegistration, WebAuthnAbortService } from '@simplewebauthn/browser'
import { ErreurApi, lire } from './api'
import {
  cleEnMemoire, cleGardee, creerCle, enOctets, fermerEnveloppe, garderCle, oublierCle, ouvrirEnveloppe, SEL, type Cle, type Secret,
} from './cle'
import { nouveauxCodes, prouver } from './codes'
import { annoncerDepart } from './onglets'

export interface Acces {
  connecte: boolean
  /** Connecté, mais sans code encore valable, mis en lieu sûr et capable d'ouvrir les positions */
  sansCodes: boolean
  /** Un code a rouvert le compte, et l'utilisateur n'a pas encore dit quelles passkeys il a toujours */
  aVerifier: boolean
  /** null si l'on n'est pas connecté */
  positions: Protection | null
  /** Connexion à My Renault de ce compte, null s'il n'y en a jamais eu */
  renault: StatutRenault | null
}

/** « a_valider » : Renault attend quelque chose de l'utilisateur, sur son propre site */
export type StatutRenault = 'active' | 'a_reconnecter' | 'a_valider'

/**
 * « sans_cle » : les positions ne sont pas enregistrées, car le compte n'a pas encore de clé pour les chiffrer.
 * « autre_passkey » : la passkey de cette connexion ne les ouvre pas.
 */
export type Protection = 'sans_cle' | 'autre_passkey' | 'protegees'

export interface Passkey {
  id: number
  nom: string
  creeeLe: string
  /** null si elle n'a pas encore servi à se connecter */
  utiliseeLe: string | null
  /** Celle qui a ouvert cette session : elle ne peut pas être supprimée */
  actuelle: boolean
  /** Créée avec un code de récupération, dont les suites restent à vérifier */
  parCode: boolean
  ouvrePositions: boolean
}

interface CompteApi {
  identifiant: string
  /** La passkey a été vérifiée il y a peu : le compte peut être modifié */
  confirme: boolean
  passkeys: Passkey[]
  codesRestants: number
  /** L'utilisateur a dit avoir mis ses codes en lieu sûr */
  codesGardes: boolean
  /** Faux pour des codes créés avant la clé des positions */
  codesOuvrentPositions: boolean
  /** Dernière fois qu'un code a servi, même s'il a été remplacé depuis */
  codeUtiliseLe: string | null
  aVerifier: boolean
  /** Durée de conservation des positions et des trajets */
  moisPositions: number
  positions: Protection
  /** Clé publique des positions de ce compte */
  publique: string | null
}

export interface Compte extends CompteApi {
  /** Ce navigateur a la clé des positions, jusqu'à la fin de la session */
  ouvertes: boolean
  /** La clé vient d'être ouverte : elle peut être confiée à une autre passkey ou à de nouveaux codes */
  transmissible: boolean
}

/** Codes à montrer une seule fois */
export interface CodesCrees {
  identifiant: string
  codes: string[]
  ouvrentPositions: boolean
  /** Les codes précédents ne rouvrent plus le compte, mais ils sont peut-être les seuls à ouvrir encore les positions */
  garderAnciens: boolean
}

/**
 * Résultat d'une demande de passkey pour les positions. « sans_prf » : elle ne sait pas donner de secret ici.
 * « echec » : la connexion est faite, mais Rétro n'a pas répondu ensuite.
 */
export type Ouverture = 'ouvertes' | 'fermees' | 'sans_prf' | 'echec'

interface CleApi { publique: string | null; enveloppe: string | null }

/** Raisons de demander une passkey, avec leur adresse dans l'API */
const ADRESSES = { inscription: '/inscription', connexion: '/connexion', ajout: '/passkeys', recuperation: '/recuperation' }
export type Action = keyof typeof ADRESSES
/** « modification » : aucune passkey n'est demandée à l'appareil */
export type Demande = Action | 'modification'

/** Échec dont le message explique à l'utilisateur ce qui se passe. Il vient le plus souvent de l'API. */
export class Refus extends Error {}
class ApiInjoignable extends Error {}

const DELAI_MS = 10_000
/** Le serveur chiffre les positions d'une ancienne version quand il reçoit la clé */
const DELAI_CLE_MS = 60_000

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

/** La passkey de cette session est censée ouvrir les positions, mais n'y arrive pas dans ce navigateur */
let impuissante = false

export const lireAcces = (_cle: string, signal: AbortSignal) => lire<Acces>('/session', signal)

export async function lireCompte(_cle: string, signal: AbortSignal): Promise<Compte> {
  const compte = await lire<CompteApi>('/compte', signal)
  // Un autre onglet a pu ouvrir un autre compte : une clé qui n'est pas celle de ce compte ne compte pas
  const transmissible = compte.publique !== null && cleEnMemoire()?.publique === compte.publique
  // Un code peut encore les ouvrir, comme avec une passkey qui n'en a jamais été capable
  const positions = compte.positions === 'protegees' && impuissante && !transmissible ? 'autre_passkey' : compte.positions
  return {
    ...compte,
    positions,
    ouvertes: compte.publique !== null && (await cleGardee())?.publique === compte.publique,
    transmissible,
    // Après un rechargement de la page, redemander la passkey : sans la clé, les nouveaux codes n'ouvriraient pas les positions
    confirme: compte.confirme && (transmissible || positions !== 'protegees'),
  }
}

/** Ouvre une session. Les autres onglets montrent peut-être encore le compte précédent. */
export async function seConnecter(annulation: AbortSignal): Promise<void> {
  await demanderPasskey('connexion', annulation)
  annoncerDepart()
}

/** Demande sa passkey à un utilisateur déjà connecté, qui attend aussi que ses positions s'ouvrent. */
export async function confirmer(annulation: AbortSignal, code?: string): Promise<Ouverture> {
  const ouverture = await demanderPasskey('connexion', annulation, code)
  if (ouverture === 'echec') throw new Refus('Votre passkey est vérifiée, mais Rétro n\'a pas pu ouvrir vos positions. Réessayez.')
  return ouverture
}

/**
 * Fait créer une passkey à l'appareil, ou lui en demande une : il la déverrouille par empreinte, visage ou code.
 * Le secret qu'elle donne ouvre la clé des positions (cle.ts). Il n'est jamais envoyé au serveur.
 * `annulation` ferme la fenêtre de l'appareil, qui peut rester bloquée dans Safari.
 * `code` : code de récupération, pour créer une passkey ou pour ouvrir les positions si celle-ci n'en est pas capable.
 */
export async function demanderPasskey(action: Action, annulation: AbortSignal, code?: string): Promise<Ouverture> {
  const adresse = ADRESSES[action]
  const corps = action === 'recuperation' && code ? { preuve: await prouver(code) } : undefined
  const { cle: cleDuCode, ...options } = await (await envoyer('POST', `${adresse}/options`, corps)).json()
  annulation.throwIfAborted()
  annulation.addEventListener('abort', () => WebAuthnAbortService.cancelCeremony())
  const aConfier = cleEnMemoire() // relevée ici : créer une passkey sur un autre appareil peut prendre plusieurs minutes
  const optionsJSON = { ...options, extensions: { prf: { eval: { first: SEL } } } }
  const reponse = action === 'connexion' ? await startAuthentication({ optionsJSON }) : await startRegistration({ optionsJSON })
  annulation.throwIfAborted()
  const secret = lireSecret(reponse.clientExtensionResults, reponse.response)
  const passkey = { ...reponse, clientExtensionResults: {} }

  if (action === 'connexion') {
    await envoyer('POST', adresse, passkey)
    const ouverture = ouvrirPositions(passkey.id, secret, code)
    // La connexion, elle, est faite : le site propose d'ouvrir les positions à nouveau
    return code ? ouverture : ouverture.catch(() => 'echec' as const)
  }

  const cle = action === 'inscription' ? secret && await creerCle()
    : action === 'ajout' ? aConfier
    : code && await ouvrirAvecCode(code, cleDuCode).catch(() => undefined)
  const protection = cle && secret ? { publique: cle.publique, enveloppe: await fermerEnveloppe(cle, secret) } : undefined
  try {
    await envoyer('POST', adresse, { ...passkey, cle: protection }, DELAI_CLE_MS)
  } catch (e) {
    // La réponse a pu se perdre après la création du compte : réessayer en créerait un second, vide
    if (e instanceof ApiInjoignable && action === 'inscription') {
      throw new Refus('Rétro n\'a pas répondu. Votre compte est peut-être créé : choisissez « J\'ai déjà un compte » et connectez-vous avant d\'en créer un autre.')
    }
    throw e
  }
  // L'ajout ne change pas de session. Sinon, la clé gardée est peut-être celle d'un autre compte.
  if (action !== 'ajout') {
    impuissante = false
    await (cle ? garderCle(cle) : oublierCle())
    // Les autres onglets montrent peut-être encore le compte précédent
    annoncerDepart()
  }
  // Certaines passkeys annoncent leur secret, mais ne le donnent qu'à la connexion suivante
  const { prf } = reponse.clientExtensionResults as { prf?: { enabled?: boolean; results?: unknown } }
  return cle ? 'ouvertes' : secret || (prf?.enabled && !prf.results) ? 'fermees' : 'sans_prf'
}

function lireSecret(
  { prf }: { prf?: { results?: { first: ArrayBuffer | ArrayBufferView } } },
  envoye: { authenticatorData?: string; attestationObject?: string },
): Secret | undefined {
  const premier = prf?.results?.first
  if (!premier) return undefined
  // Selon le navigateur, c'est un ArrayBuffer ou une vue sur un ArrayBuffer
  const octets = ArrayBuffer.isView(premier) ? new Uint8Array(premier.buffer, premier.byteOffset, premier.byteLength) : new Uint8Array(premier)
  // Un gestionnaire de mots de passe qui répondrait autre chose donnerait une clé facile à deviner
  if (octets.length !== 32) return undefined
  // Safari 26.4 rend, avec une clé USB, la réponse encore chiffrée de la clé (bug WebKit 311099). Elle figure aussi dans ce
  // qui est envoyé au serveur, et changerait à chaque fois : ce n'est pas un secret.
  if ([envoye.authenticatorData, envoye.attestationObject].some((donnees) => donnees && contient(enOctets(donnees), octets))) return undefined
  return { usage: 'passkey', valeur: new Uint8Array(octets) }
}

const contient = (donnees: Uint8Array, morceau: Uint8Array) =>
  donnees.some((_, i) => i + morceau.length <= donnees.length && morceau.every((octet, j) => donnees[i + j] === octet))

const ouvrirAvecCode = async (code: string, { publique, enveloppe }: CleApi) =>
  publique && enveloppe ? ouvrirEnveloppe(enveloppe, publique, { usage: 'code', valeur: new TextEncoder().encode(code) }) : undefined

/** Après une connexion : ouvre la clé du compte, la crée s'il n'en a pas, ou la confie à cette passkey si l'on peut. */
async function ouvrirPositions(passkey: string, secret: Secret | undefined, code: string | undefined): Promise<Ouverture> {
  const compte = await lire<CleApi>('/cle', new AbortController().signal)
  const { publique, enveloppe } = compte
  impuissante = false
  if (publique && enveloppe) {
    const cle = secret && await ouvrirEnveloppe(enveloppe, publique, secret).catch(() => undefined)
    impuissante = !cle
    if (cle) {
      await garderCle(cle)
      return 'ouvertes'
    }
  }
  let cle: Cle | undefined
  if (!publique) cle = secret && await creerCle()
  else if (code) cle = await ouvrirAvecCode(code, await (await envoyer('POST', '/cle/code', { preuve: await prouver(code) })).json())
  else if (cleEnMemoire()?.publique === publique) cle = cleEnMemoire()
  if (cle) {
    if (secret) {
      await envoyer('PUT', '/cle', { passkey, publique: cle.publique, enveloppe: await fermerEnveloppe(cle, secret) }, DELAI_CLE_MS)
      impuissante = false
    }
    await garderCle(cle)
    return secret ? 'ouvertes' : 'sans_prf'
  }
  // La clé gardée reste utilisable si elle est bien celle de ce compte
  if (!publique || (await cleGardee())?.publique !== publique) await oublierCle()
  return secret ? 'fermees' : 'sans_prf'
}

/** Crée des codes de récupération, qui annulent les précédents. Ils ouvrent aussi les positions, si la clé du compte est ouverte. */
export async function creerCodes(): Promise<CodesCrees> {
  const { signal } = new AbortController()
  const [{ identifiant, positions }, { publique }] = await Promise.all([lireCompte('', signal), lire<CleApi>('/cle', signal)])
  const cle = cleEnMemoire()?.publique === publique ? cleEnMemoire() : undefined
  // Si rien ne l'ouvre ici, les nouveaux codes ne rouvriront que le compte. Le serveur garde alors de quoi l'ouvrir avec les précédents.
  if (publique && !cle && positions === 'protegees') throw new Refus('Confirmez d\'abord avec votre passkey.')
  const codes = nouveauxCodes()
  const enveloppes = cle
    ? await Promise.all(codes.map((code) => fermerEnveloppe(cle, { usage: 'code', valeur: new TextEncoder().encode(code) })))
    : null
  try {
    await envoyer('PUT', '/codes', { preuves: await Promise.all(codes.map(prouver)), publique: cle?.publique ?? null, enveloppes })
  } catch (e) {
    // La réponse a pu se perdre après l'enregistrement
    if (e instanceof ApiInjoignable) {
      throw new Refus('Rétro n\'a pas répondu. Vos codes précédents ne marchent peut-être plus : recommencez pour en avoir de nouveaux.')
    }
    throw e
  }
  return { identifiant, codes, ouvrentPositions: enveloppes !== null, garderAnciens: publique !== null && !cle }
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

/**
 * Après une récupération : supprime les passkeys que l'utilisateur n'a plus. Une liste vide dit qu'il les a toutes.
 * `passkeys` : celles qu'il voyait. L'API refuse si un voleur, par exemple, en a ajouté une entre-temps.
 */
export async function verifierPasskeys(compte: string, passkeys: Passkey[], perdues: number[]): Promise<void> {
  const gardees = passkeys.map((p) => p.id).filter((id) => !perdues.includes(id))
  await envoyer('POST', '/passkeys/verification', { compte, perdues, gardees })
}

/** Vrai si plus aucune passkey n'ouvrirait les positions une fois celles-ci supprimées */
export const fermeraitPositions = (passkeys: Passkey[], supprimees: number[]) =>
  passkeys.some((p) => p.ouvrePositions) && !passkeys.some((p) => p.ouvrePositions && !supprimees.includes(p.id))

/** Durées de conservation proposées, en mois (retro/acces.py) */
export const DUREES = [1, 3, 6, 12, 24]

export const enMois = (mois: number) => `${mois} mois`

/** Une durée plus courte efface aussitôt les trajets plus anciens. Refusé si le compte ou la durée affichés ont changé. */
export async function choisirDuree(compte: string, affichee: number, mois: number): Promise<void> {
  await envoyer('PUT', '/compte/conservation', { compte, affichee, mois })
}

/** Efface le compte et toutes ses données, sans retour possible. Refusé si la passkey a ouvert un autre compte que `compte`. */
export async function supprimerCompte(compte: string, fermerSessions: boolean): Promise<void> {
  await envoyer('POST', '/compte/suppression', { compte, fermerSessions })
  await oublierCle()
  annoncerDepart()
}

export async function seDeconnecter(): Promise<void> {
  await envoyer('DELETE', '/session')
  await oublierCle()
  annoncerDepart()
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
