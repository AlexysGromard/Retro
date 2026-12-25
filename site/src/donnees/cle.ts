// Clé des positions : créée et ouverte ici seulement. Le serveur chiffre avec la clé publique (retro/positions.py) et garde
// la clé privée dans des « enveloppes », que seuls une passkey ou un code de récupération ouvrent.
import { AEAD_AES_256_GCM, CipherSuite, KDF_HKDF_SHA256, KEM_DHKEM_P256_HKDF_SHA256, type KeyPair } from 'hpke'
import type { Coordonnees } from './types'

const SUITE = new CipherSuite(KEM_DHKEM_P256_HKDF_SHA256, KDF_HKDF_SHA256, AEAD_AES_256_GCM)
const TAILLE_PUBLIQUE = 65, TAILLE_PRIVEE = 32, TAILLE_IV = 12
const TAILLE_ENVELOPPE = TAILLE_IV + TAILLE_PRIVEE + TAILLE_PUBLIQUE + 16

/**
 * Demandé à l'appareil avec chaque passkey, qui répond par un secret qu'elle seule peut redonner (extension PRF).
 * À ne jamais changer, comme les usages : plus aucune enveloppe ne s'ouvrirait.
 */
export const SEL = new TextEncoder().encode('retro positions prf v1')
const USAGES = { passkey: 'retro positions enveloppe passkey v1', code: 'retro positions enveloppe code v1' }

/** Ce qui ouvre une enveloppe : il ne quitte jamais ce navigateur */
export interface Secret { usage: keyof typeof USAGES; valeur: Uint8Array<ArrayBuffer> }

/** Clé relue d'une enveloppe : de quoi en faire d'autres, pour une nouvelle passkey ou de nouveaux codes */
export interface Cle { publique: string; privee: Uint8Array<ArrayBuffer> }

const texte = new TextEncoder()
export const enBase64 = (octets: Uint8Array) =>
  btoa(String.fromCharCode(...octets)).replaceAll('+', '-').replaceAll('/', '_').replaceAll('=', '')
export const enOctets = (base64: string) =>
  Uint8Array.from(atob(base64.replaceAll('-', '+').replaceAll('_', '/')), (signe) => signe.charCodeAt(0))

export async function creerCle(): Promise<Cle> {
  const paire = await SUITE.GenerateKeyPair(true)
  return {
    publique: enBase64(await SUITE.SerializePublicKey(paire.publicKey)),
    privee: new Uint8Array(await SUITE.SerializePrivateKey(paire.privateKey)),
  }
}

async function serrure({ usage, valeur }: Secret) {
  const secret = await crypto.subtle.importKey('raw', valeur, 'HKDF', false, ['deriveKey'])
  return crypto.subtle.deriveKey(
    { name: 'HKDF', hash: 'SHA-256', salt: new Uint8Array(), info: texte.encode(USAGES[usage]) },
    secret, { name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt'])
}

export async function fermerEnveloppe(cle: Cle, secret: Secret): Promise<string> {
  const iv = crypto.getRandomValues(new Uint8Array(TAILLE_IV))
  const contenu = new Uint8Array([...cle.privee, ...enOctets(cle.publique)])
  const ferme = await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, await serrure(secret), contenu)
  return enBase64(new Uint8Array([...iv, ...new Uint8Array(ferme)]))
}

/**
 * Une passkey peut avoir plusieurs enveloppes, à la suite : son secret change parfois d'un appareil à l'autre.
 * Échoue si le secret n'en ouvre aucune, ou si la clé n'est pas celle annoncée : les prochaines positions seraient illisibles.
 */
export async function ouvrirEnveloppe(enveloppes: string, publique: string, secret: Secret): Promise<Cle> {
  const octets = enOctets(enveloppes), cle = await serrure(secret)
  const essais = Array.from({ length: Math.ceil(octets.length / TAILLE_ENVELOPPE) }, (_, i) => {
    const enveloppe = octets.subarray(i * TAILLE_ENVELOPPE, (i + 1) * TAILLE_ENVELOPPE)
    return crypto.subtle.decrypt({ name: 'AES-GCM', iv: enveloppe.subarray(0, TAILLE_IV) }, cle, enveloppe.subarray(TAILLE_IV))
  })
  const contenu = new Uint8Array(await Promise.any(essais))
  if (enBase64(contenu.subarray(TAILLE_PRIVEE)) !== publique) throw new Error('Clé inattendue')
  return { publique, privee: contenu.slice(0, TAILLE_PRIVEE) }
}

// Clé en mémoire : elle permet de modifier le compte pendant quelques minutes, comme la session confirmée du serveur
const DUREE_MEMOIRE_MS = 5 * 60_000
let memoire: Cle | undefined
let oubli: ReturnType<typeof setTimeout> | undefined

function memoriser(cle: Cle | undefined) {
  clearTimeout(oubli)
  memoire = cle
  if (cle) oubli = setTimeout(() => { memoire = undefined }, DUREE_MEMOIRE_MS)
}

/** La clé, si une passkey ou un code vient de l'ouvrir dans cette page */
export const cleEnMemoire = () => memoire

// Clé gardée par le navigateur tant qu'on est connecté : utilisable pour lire, mais impossible à copier
interface Gardee { publique: string; paire: KeyPair<CryptoKey> }

function ranger<T>(mode: IDBTransactionMode, agir: (range: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  return new Promise((reussir, echouer) => {
    const ouverture = indexedDB.open('retro', 1)
    ouverture.onupgradeneeded = () => ouverture.result.createObjectStore('cles')
    ouverture.onerror = () => echouer(ouverture.error)
    ouverture.onsuccess = () => {
      const base = ouverture.result
      try {
        const transaction = base.transaction('cles', mode)
        const demande = agir(transaction.objectStore('cles'))
        transaction.oncomplete = () => { base.close(); reussir(demande.result) }
        transaction.onabort = () => { base.close(); echouer(transaction.error) }
      } catch (e) { // par exemple un navigateur qui ne sait pas ranger une clé
        base.close()
        echouer(e)
      }
    }
  })
}

/** Sans stockage, en navigation privée par exemple, la clé ne sert que jusqu'au prochain chargement de la page */
let sansStockage: Gardee | undefined

export async function garderCle(cle: Cle): Promise<void> {
  const gardee = {
    publique: cle.publique,
    paire: {
      privateKey: await SUITE.DeserializePrivateKey(cle.privee, false),
      publicKey: await SUITE.DeserializePublicKey(enOctets(cle.publique)),
    },
  }
  memoriser(cle)
  dechiffrees.clear()
  sansStockage = undefined
  await ranger('readwrite', (range) => range.put(gardee, 'positions')).catch(() => { sansStockage = gardee })
}

export async function cleGardee(): Promise<Gardee | undefined> {
  return sansStockage ?? await ranger<Gardee | undefined>('readonly', (range) => range.get('positions')).catch(() => undefined)
}

/** À la fin de la session, ou quand un autre compte s'ouvre. */
export async function oublierCle(): Promise<void> {
  memoriser(undefined)
  dechiffrees.clear()
  sansStockage = undefined
  await ranger('readwrite', (range) => range.delete('positions')).catch(() => undefined)
}

const TAILLE_CORRECTION = 256
const contexteDuPlein = (vehiculeId: number, vuLe: Date) => texte.encode(`retro plein v1 ${vehiculeId} ${vuLe.toISOString()}`)

/** Correction d'un plein, que seul ce compte relira. Toujours la même taille : elle ne donne aucun indice sur la station. */
export async function fermerCorrection(correction: unknown, vehiculeId: number, vuLe: Date, { paire }: Gardee): Promise<string> {
  const clair = texte.encode(JSON.stringify(correction))
  if (clair.length > TAILLE_CORRECTION) throw new Error('Correction trop longue')
  const complet = new Uint8Array(TAILLE_CORRECTION).fill(0x20) // des espaces, que JSON ignore
  complet.set(clair)
  const { encapsulatedSecret, ciphertext } = await SUITE.Seal(paire.publicKey, complet, { info: contexteDuPlein(vehiculeId, vuLe) })
  return enBase64(new Uint8Array([...encapsulatedSecret, ...ciphertext]))
}

/** null si elle ne s'ouvre pas avec cette clé, ou si elle a été écrite pour un autre plein */
export async function ouvrirCorrection(chiffree: string, vehiculeId: number, vuLe: Date, { paire }: Gardee): Promise<unknown> {
  try {
    const octets = enOctets(chiffree)
    const clair = await SUITE.Open(paire, octets.subarray(0, TAILLE_PUBLIQUE), octets.subarray(TAILLE_PUBLIQUE), {
      info: contexteDuPlein(vehiculeId, vuLe),
    })
    return JSON.parse(new TextDecoder().decode(clair))
  } catch {
    return null
  }
}

/** Positions déjà lues : la page les relit chaque minute */
const dechiffrees = new Map<string, Coordonnees>()

/** null si la position ne s'ouvre pas avec cette clé */
export async function dechiffrer(chiffree: string, vehiculeId: number, { paire }: Gardee): Promise<Coordonnees | null> {
  const connue = dechiffrees.get(chiffree)
  if (connue) return connue
  try {
    const octets = enOctets(chiffree)
    const clair = await SUITE.Open(paire, octets.subarray(0, TAILLE_PUBLIQUE), octets.subarray(TAILLE_PUBLIQUE), {
      info: texte.encode(`retro position v1 ${vehiculeId}`),
    })
    const nombres = new DataView(clair.buffer, clair.byteOffset, clair.byteLength)
    const position: Coordonnees = [nombres.getFloat64(8), nombres.getFloat64(0)]
    dechiffrees.set(chiffree, position)
    return position
  } catch {
    return null
  }
}
