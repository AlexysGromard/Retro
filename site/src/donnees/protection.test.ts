// La clé des positions de bout en bout, avec un faux serveur et de faux appareils : qui ouvre quoi, et ce qui est envoyé.
import { startAuthentication, startRegistration } from '@simplewebauthn/browser'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { confirmer, creerCodes, demanderPasskey, fermeraitPositions, lireCompte, seDeconnecter, supprimerCompte, type Passkey } from './acces'
import { cleEnMemoire, cleGardee, creerCle, enBase64, enOctets, garderCle, oublierCle } from './cle'
import { prouver } from './codes'

vi.mock('@simplewebauthn/browser', () => ({
  startAuthentication: vi.fn(), startRegistration: vi.fn(), WebAuthnAbortService: { cancelCeremony: vi.fn() },
}))

const signal = new AbortController().signal
/** Appareil : un secret PRF propre à chaque passkey. `creation` est faux s'il ne le donne qu'à la connexion. */
interface Appareil { id: string; secret?: Uint8Array; creation?: boolean; donnees?: string }
const appareil = (id: string, options: Partial<Appareil> = {}): Appareil => ({ id, secret: crypto.getRandomValues(new Uint8Array(32)), creation: true, ...options })

/** Ce que garde le serveur (retro/comptes.py) */
let serveur: { publique: string | null; passkeys: Record<string, string | null>; codes: Record<string, string | null>; session: string }
let envois: string[]
let coupure: string | undefined

beforeEach(() => {
  serveur = { publique: null, passkeys: {}, codes: {}, session: '' }
  envois = []
  coupure = undefined
  vi.stubGlobal('fetch', vi.fn(async (adresse: string, options?: RequestInit) => {
    const corps = options?.body ? JSON.parse(options.body as string) : undefined
    const demande = `${options?.method ?? 'GET'} ${adresse.replace('/api', '')}`
    if (demande === coupure) throw new TypeError('Failed to fetch')
    if (options?.body) envois.push(options.body as string)
    const ajouter = () => { serveur.passkeys[corps.id] = corps.cle?.publique === serveur.publique ? corps.cle?.enveloppe ?? null : null }
    const actions: Record<string, () => unknown> = {
      'POST /inscription': () => { serveur.publique = corps.cle?.publique ?? null; ajouter(); serveur.session = corps.id },
      'POST /passkeys': ajouter,
      'POST /connexion': () => { serveur.session = corps.id },
      'POST /recuperation/options': () => ({ cle: { publique: serveur.publique, enveloppe: serveur.codes[corps.preuve] } }),
      'POST /recuperation': () => { ajouter(); serveur.session = corps.id },
      'GET /cle': () => ({ publique: serveur.publique, enveloppe: serveur.passkeys[serveur.session] }),
      'PUT /cle': () => {
        serveur.publique ??= corps.publique
        if (serveur.publique !== corps.publique || serveur.session !== corps.passkey) throw new Error('refusé')
        serveur.passkeys[corps.passkey] = enBase64(new Uint8Array([
          ...enOctets(serveur.passkeys[corps.passkey] ?? ''), ...enOctets(corps.enveloppe)]))
      },
      'POST /cle/code': () => ({ publique: serveur.publique, enveloppe: serveur.codes[corps.preuve] }),
      'PUT /codes': () => { serveur.codes = Object.fromEntries(corps.preuves.map((p: string, i: number) => [p, corps.enveloppes?.[i] ?? null])) },
      'GET /compte': () => ({
        identifiant: 'retro-abc234', confirme: true, publique: serveur.publique, codesOuvrentPositions: Object.values(serveur.codes).some(Boolean),
        positions: !serveur.publique ? 'sans_cle' : serveur.passkeys[serveur.session] ? 'protegees' : 'autre_passkey',
      }),
    }
    return Response.json(actions[demande]?.() ?? {})
  }))
})

afterEach(async () => {
  vi.unstubAllGlobals()
  vi.resetAllMocks()
  await oublierCle()
})

function utiliser({ id, secret, creation, donnees }: Appareil) {
  const reponse = (donne: boolean | undefined) => ({ id, response: { authenticatorData: donnees }, clientExtensionResults: secret ? { prf: { enabled: true, ...(donne && { results: { first: secret } }) } } : {} })
  vi.mocked(startRegistration).mockResolvedValue(reponse(creation) as never)
  vi.mocked(startAuthentication).mockResolvedValue(reponse(true) as never)
}
const inscrire = async (a: Appareil) => { utiliser(a); return demanderPasskey('inscription', signal) }
const connecter = async (a: Appareil, code?: string) => { utiliser(a); return demanderPasskey('connexion', signal, code) }
const recuperer = async (a: Appareil, code: string) => { utiliser(a); return demanderPasskey('recuperation', signal, code) }
/** Comme en rechargeant la page dans un navigateur neuf */
const quitter = () => oublierCle()
const cleOuverte = async () => (await cleGardee())?.publique

it('sait quand supprimer des passkeys ferait perdre les positions', () => {
  const passkeys = [[1, true], [2, true], [3, false]].map(([id, ouvrePositions]) => ({ id, ouvrePositions }) as Passkey)
  expect([[1], [1, 3], [1, 2], []].map((ids) => fermeraitPositions(passkeys, ids))).toEqual([false, false, true, false])
  // Aucune ne les ouvrait déjà : rien de plus n'est perdu
  expect(fermeraitPositions(passkeys.slice(2), [3])).toBe(false)
})

describe('clé des positions', () => {
  it("naît à l'inscription, puis s'ouvre avec la même passkey", async () => {
    const mac = appareil('mac')
    expect(await inscrire(mac)).toBe('ouvertes')
    const publique = serveur.publique
    await quitter()
    expect(await connecter(mac)).toBe('ouvertes')
    expect([serveur.publique, await cleOuverte()]).toEqual([publique, publique])
  })

  it("s'ouvre avec une seconde passkey, puis avec un code", async () => {
    await inscrire(appareil('mac'))
    const publique = serveur.publique
    const telephone = appareil('telephone'), neuf = appareil('neuf')
    utiliser(telephone)
    await demanderPasskey('ajout', signal)
    const { codes, ouvrentPositions } = await creerCodes()
    expect(ouvrentPositions).toBe(true)
    await quitter()
    expect(await connecter(telephone)).toBe('ouvertes')
    await quitter()
    expect(await recuperer(neuf, codes[4])).toBe('ouvertes')
    await quitter()
    expect(await connecter(neuf)).toBe('ouvertes')
    expect(await cleOuverte()).toBe(publique)
  })

  it("n'envoie ni le secret d'une passkey, ni un code, ni la clé privée", async () => {
    const mac = appareil('mac'), telephone = appareil('telephone')
    await inscrire(mac)
    const privee = cleEnMemoire()!.privee
    utiliser(telephone)
    await demanderPasskey('ajout', signal)
    const { codes } = await creerCodes()
    await connecter(mac)
    await recuperer(appareil('neuf'), codes[0])
    const envoye = envois.join('\n')
    for (const secret of [mac.secret!, telephone.secret!, privee]) {
      expect(envoye).not.toContain(enBase64(secret))
      expect(envoye).not.toContain(btoa(String.fromCharCode(...secret)).replaceAll('=', ''))
      expect(envoye).not.toContain([...secret].map((o) => o.toString(16).padStart(2, '0')).join(''))
      expect(envoye).not.toContain([...secret].join(','))
      expect(envoye).not.toContain(JSON.stringify({ ...secret }).slice(1, -1))
    }
    for (const code of codes) expect(envoye).not.toContain(code)
    expect(envoye).not.toContain('"prf"')
  })

  it('attend la première connexion si la création ne donne pas le secret', async () => {
    const samsung = appareil('samsung', { creation: false })
    expect(await inscrire(samsung)).toBe('fermees') // le site attend avant de créer des codes
    expect(serveur.publique).toBeNull()
    expect(await connecter(samsung)).toBe('ouvertes')
    await quitter()
    expect(await connecter(samsung)).toBe('ouvertes')
  })

  it("n'est pas créée par une passkey sans PRF, ni par une réponse trop courte", async () => {
    for (const secret of [undefined, new Uint8Array(0), new Uint8Array(16)]) {
      const vieux = appareil('vieux', { secret })
      expect([await inscrire(vieux), await connecter(vieux)]).toEqual(['sans_prf', 'sans_prf'])
      expect([serveur.publique, await cleOuverte()]).toEqual([null, undefined])
    }
  })

  it("se confie à une passkey ajoutée sans secret, en confirmant avec elle", async () => {
    const samsung = appareil('samsung', { creation: false })
    await inscrire(appareil('mac'))
    utiliser(samsung)
    await demanderPasskey('ajout', signal)
    expect(serveur.passkeys.samsung).toBeNull()
    expect(await connecter(samsung)).toBe('ouvertes')
    await quitter()
    expect(await connecter(samsung)).toBe('ouvertes')
  })

  it("n'est jamais remplacée quand une autre passkey ne l'ouvre pas", async () => {
    const mac = appareil('mac'), autre = appareil('autre')
    await inscrire(mac)
    const publique = serveur.publique
    serveur.passkeys.autre = null
    await quitter()
    expect(await connecter(autre)).toBe('fermees')
    expect([serveur.publique, await cleOuverte()]).toEqual([publique, undefined])
    expect(await lireCompte('', signal)).toMatchObject({ positions: 'autre_passkey', ouvertes: false, transmissible: false })
  })

  it("s'ouvre avec un code depuis une passkey qui n'en est pas capable, et la rend capable si possible", async () => {
    const autre = appareil('autre'), vieux = appareil('vieux', { secret: undefined })
    await inscrire(appareil('mac'))
    const publique = serveur.publique
    const { codes } = await creerCodes()
    serveur.passkeys.autre = serveur.passkeys.vieux = null
    await quitter()
    expect(await connecter(vieux, codes[1])).toBe('sans_prf')
    expect([await cleOuverte(), serveur.passkeys.vieux]).toEqual([publique, null])
    await quitter()
    expect(await connecter(autre, codes[1])).toBe('ouvertes')
    await quitter()
    expect(await connecter(autre)).toBe('ouvertes')
  })

  it("d'un autre compte est oubliée à la connexion", async () => {
    await garderCle(await creerCle())
    serveur = { ...serveur, publique: 'autre', passkeys: { vieux: null } }
    expect(await connecter(appareil('vieux', { secret: undefined }))).toBe('sans_prf')
    expect(await cleOuverte()).toBeUndefined()
  })

  it("d'un autre compte est oubliée à l'inscription, même avec une passkey sans PRF", async () => {
    await garderCle(await creerCle())
    expect(await inscrire(appareil('vieux', { secret: undefined }))).toBe('sans_prf')
    expect(await cleOuverte()).toBeUndefined()
  })

  it('est oubliée en se déconnectant, ou en supprimant son compte', async () => {
    for (const partir of [seDeconnecter, () => supprimerCompte('retro-abc234', false)]) {
      await inscrire(appareil('mac'))
      expect(await cleOuverte()).toBeDefined()
      await partir()
      expect([await cleOuverte(), cleEnMemoire()]).toEqual([undefined, undefined])
    }
  })

  it("s'ouvre avec un code si l'enveloppe de la passkey est abîmée, puis la répare", async () => {
    const mac = appareil('mac')
    await inscrire(mac)
    const { codes } = await creerCodes()
    serveur.passkeys.mac = enBase64(new Uint8Array(125))
    await quitter()
    expect(await connecter(mac)).toBe('fermees')
    expect(await connecter(mac, codes[0])).toBe('ouvertes')
    await quitter()
    expect(await connecter(mac)).toBe('ouvertes')
  })

  it("s'ouvre avec chacun des secrets que donne une même passkey, sur place ou par QR code", async () => {
    const surPlace = appareil('iphone'), parQrCode = appareil('iphone')
    await inscrire(surPlace)
    await quitter()
    await garderCle(await creerCle()) // la clé d'un autre compte n'aide pas
    expect(await connecter(parQrCode)).toBe('fermees')
    await connecter(surPlace)
    expect(await connecter(parQrCode)).toBe('ouvertes') // confiée depuis la mémoire
    for (const maniere of [surPlace, parQrCode, surPlace]) {
      await quitter()
      expect(await connecter(maniere)).toBe('ouvertes')
    }
  })

  it("n'est pas confiée à un secret qui part aussi au serveur (clé USB dans Safari 26.4)", async () => {
    const usb = appareil('usb')
    usb.donnees = enBase64(new Uint8Array([1, 2, 3, ...usb.secret!, 4]))
    expect(await inscrire(usb)).toBe('sans_prf')
    expect(await connecter(usb)).toBe('sans_prf')
    expect(serveur.publique).toBeNull()
  })

  it("d'un autre compte, ouvert dans un autre onglet, n'est pas prise pour la bonne", async () => {
    await inscrire(appareil('mac'))
    serveur = { publique: (await creerCle()).publique, passkeys: { b: null }, codes: {}, session: 'b' }
    expect(await lireCompte('', signal)).toMatchObject({ ouvertes: false, transmissible: false })
  })

  it("en panne n'empêche pas de se connecter", async () => {
    const mac = appareil('mac')
    await inscrire(mac)
    await quitter()
    coupure = 'GET /cle'
    expect(await connecter(mac)).toBe('echec')
    utiliser(mac)
    await expect(confirmer(signal)).rejects.toThrow('Réessayez')
  })

  it("s'ouvre avec un code là où la passkey, capable ailleurs, ne donne pas son secret", async () => {
    const iphone = appareil('iphone')
    await inscrire(iphone)
    const { codes } = await creerCodes()
    await quitter()
    const ancien = { ...iphone, secret: undefined }
    expect(await lireCompte('', signal)).toMatchObject({ positions: 'protegees', confirme: false })
    expect(await connecter(ancien)).toBe('sans_prf')
    // Le reste du compte se modifie normalement
    expect(await lireCompte('', signal)).toMatchObject({ positions: 'autre_passkey', confirme: true, ouvertes: false })
    expect(await connecter(ancien, codes[0])).toBe('sans_prf')
    expect(await lireCompte('', signal)).toMatchObject({ positions: 'protegees', confirme: true, ouvertes: true })
    await quitter()
    expect(await connecter(iphone)).toBe('ouvertes') // son enveloppe n'a pas été touchée
    expect(await lireCompte('', signal)).toMatchObject({ positions: 'protegees', confirme: true })
  })

  it('utilisable jusqu\'au rechargement si le navigateur refuse de la ranger', async () => {
    const base = { close: vi.fn(), transaction: () => { throw new DOMException('refusé', 'DataCloneError') } }
    vi.stubGlobal('indexedDB', { open: () => {
      const ouverture = { result: base, onsuccess: () => undefined }
      queueMicrotask(() => ouverture.onsuccess())
      return ouverture
    } })
    expect(await inscrire(appareil('prive'))).toBe('ouvertes')
    expect(await cleOuverte()).toBe(serveur.publique)
    expect(base.close).toHaveBeenCalled()
  })
})

describe('codes', () => {
  it("sont refusés tant que la clé n'est pas ouverte : ils n'ouvriraient pas les positions", async () => {
    await inscrire(appareil('mac'))
    await quitter()
    expect(await lireCompte('', signal)).toMatchObject({ confirme: false }) // le site redemande d'abord la passkey
    await expect(creerCodes()).rejects.toThrow('Confirmez')
    await garderCle(await creerCle()) // celle d'un autre compte
    await expect(creerCodes()).rejects.toThrow('Confirmez')
    expect(serveur.codes).toEqual({})
  })

  it("rouvrent seulement le compte si rien n'ouvre la clé ici", async () => {
    await inscrire(appareil('perdue'))
    await creerCodes()
    serveur.passkeys.secours = null
    await quitter()
    await connecter(appareil('secours'))
    expect(await creerCodes()).toMatchObject({ ouvrentPositions: false, garderAnciens: true })
    expect(Object.keys(serveur.codes)).toHaveLength(10)
  })

  it('sans clé, rouvrent seulement le compte', async () => {
    await inscrire(appareil('vieux', { secret: undefined }))
    const { codes, ...reste } = await creerCodes()
    expect(reste).toMatchObject({ ouvrentPositions: false, garderAnciens: false })
    expect(serveur.codes[await prouver(codes[0])]).toBeNull()
  })
})
