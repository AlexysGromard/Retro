import { startAuthentication, startRegistration, WebAuthnAbortService } from '@simplewebauthn/browser'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { creerCodes, demanderPasskey, expliquer, garderCodes, supprimerCompte, type Action } from './acces'
import { prouver } from './codes'

vi.mock('@simplewebauthn/browser', () => ({
  startAuthentication: vi.fn(), startRegistration: vi.fn(), WebAuthnAbortService: { cancelCeremony: vi.fn() },
}))

const erreur = (name: string) => Object.assign(new Error('Message technique en anglais'), { name })
const vide = () => new Response(null, { status: 204 })

afterEach(() => {
  vi.unstubAllGlobals()
  vi.resetAllMocks()
})

describe('demanderPasskey', () => {
  it.each([
    ['inscription', '/api/inscription', startRegistration], ['connexion', '/api/connexion', startAuthentication],
    ['ajout', '/api/passkeys', startRegistration],
  ] as const)(
    "%s : transmet les options de l'API à l'appareil, puis sa passkey à l'API", async (action, chemin, appareil) => {
      const api = vi.fn().mockResolvedValueOnce(Response.json({ challenge: 'abc' })).mockResolvedValueOnce(vide())
      vi.stubGlobal('fetch', api)
      vi.mocked(appareil as () => Promise<unknown>).mockResolvedValue({ id: 'passkey', clientExtensionResults: {} })
      await demanderPasskey(action, new AbortController().signal)
      expect(appareil).toHaveBeenCalledWith({ optionsJSON: { challenge: 'abc', extensions: { prf: { eval: { first: expect.any(Uint8Array) } } } } })
      expect(api.mock.calls.slice(0, 2).map(([adresse, { method, body }]) => [method, adresse, body])).toEqual([
        ['POST', `${chemin}/options`, undefined],
        ['POST', chemin, '{"id":"passkey","clientExtensionResults":{}}'],
      ])
    })

  it('conseille de se connecter si la réponse à une inscription se perd, au lieu de créer un second compte', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce(Response.json({})).mockRejectedValueOnce(new TypeError('Failed to fetch')))
    vi.mocked(startRegistration).mockResolvedValue({ clientExtensionResults: {} } as never)
    const erreur: unknown = await demanderPasskey('inscription', new AbortController().signal).catch((e: unknown) => e)
    expect(expliquer(erreur, 'inscription')).toMatch(/peut-être créé.*connectez-vous/)
  })

  it("n'ouvre pas la fenêtre de l'appareil si l'on annule pendant que l'API répond", async () => {
    const essai = new AbortController()
    vi.stubGlobal('fetch', async () => { essai.abort(); return Response.json({}) })
    await expect(demanderPasskey('inscription', essai.signal)).rejects.toThrow()
    expect(startRegistration).not.toHaveBeenCalled()
  })

  it("ferme la fenêtre de l'appareil et n'envoie rien si l'on annule ensuite", async () => {
    const essai = new AbortController()
    const api = vi.fn(async () => Response.json({}))
    vi.stubGlobal('fetch', api)
    vi.mocked(startRegistration).mockImplementation(async () => { essai.abort(); return {} as never })
    await expect(demanderPasskey('inscription', essai.signal)).rejects.toThrow()
    expect(WebAuthnAbortService.cancelCeremony).toHaveBeenCalledOnce()
    expect(api).toHaveBeenCalledOnce()
  })
})

describe('codes de récupération', () => {
  it("n'envoie que des preuves, jamais les codes", async () => {
    const api = vi.fn(async (adresse: string, _options?: RequestInit) => adresse === '/api/codes' ? vide() : Response.json({ identifiant: 'retro-abc234', publique: null }))
    vi.stubGlobal('fetch', api)
    const { identifiant, codes } = await creerCodes()
    expect(identifiant).toBe('retro-abc234')
    expect(codes).toHaveLength(10)
    const [adresse, options] = api.mock.calls.at(-1)!
    const body = options!.body as string
    expect([options!.method, adresse]).toEqual(['PUT', '/api/codes'])
    expect(JSON.parse(body)).toMatchObject({ publique: null, enveloppes: null })
    expect(JSON.parse(body).preuves).toEqual(await Promise.all(codes.map(prouver)))
    for (const code of codes) expect(body).not.toContain(code)
  })

  it('prévient que les anciens codes sont peut-être annulés quand la réponse se perd', async () => {
    vi.stubGlobal('fetch', async (adresse: string) => {
      if (adresse === '/api/codes') throw new TypeError('Failed to fetch')
      return Response.json({ identifiant: 'retro-abc234', publique: null })
    })
    const erreur: unknown = await creerCodes().catch((e: unknown) => e)
    expect(expliquer(erreur, 'modification')).toMatch('Vos codes précédents ne marchent peut-être plus')
  })

  it('dit lesquels sont en lieu sûr, sans envoyer de code', async () => {
    const api = vi.fn(async () => vide())
    vi.stubGlobal('fetch', api)
    await garderCodes(['0123456789ABCDEFGHJKMNPQR'])
    expect(api).toHaveBeenCalledWith('/api/codes/gardes', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ preuve: await prouver('0123456789ABCDEFGHJKMNPQR') }),
    }))
  })

  it("n'envoie que la preuve du code tapé", async () => {
    const api = vi.fn().mockResolvedValueOnce(Response.json({ cle: { publique: null, enveloppe: null } })).mockResolvedValueOnce(vide())
    vi.stubGlobal('fetch', api)
    vi.mocked(startRegistration).mockResolvedValue({ clientExtensionResults: {} } as never)
    await demanderPasskey('recuperation', new AbortController().signal, '0123456789ABCDEFGHJKMNPQR')
    expect(JSON.stringify(api.mock.calls)).not.toContain('ABCDE')
    expect(api.mock.calls[0][1].body).toBe(JSON.stringify({ preuve: await prouver('0123456789ABCDEFGHJKMNPQR') }))
  })
})

/** Message montré quand l'API donne cette réponse. */
async function apresReponse(reponse: () => Promise<Response>, action: Action = 'connexion') {
  vi.stubGlobal('fetch', vi.fn(reponse))
  return demanderPasskey(action, new AbortController().signal).then(() => 'aucune erreur', (e: unknown) => expliquer(e, action))
}

describe('expliquer', () => {
  it("reprend l'explication de l'API", async () => {
    const refus = async () => Response.json({ detail: 'Un compte existe déjà : connectez-vous.' }, { status: 403 })
    expect(await apresReponse(refus)).toBe('Un compte existe déjà : connectez-vous.')
  })

  it.each([
    ['le réseau est coupé', () => Promise.reject(new TypeError('Failed to fetch'))],
    ["le proxy ne joint pas l'API", async () => new Response('<html>', { status: 502 })],
    ["l'API donne une erreur illisible", async () => Response.json({ detail: [{ type: 'missing' }] }, { status: 422 })],
  ])('dit que Rétro ne répond pas quand %s', async (_cas, reponse) => {
    expect(await apresReponse(reponse)).toMatch('Rétro ne répond pas')
  })

  it.each([
    ['inscription', 'NotAllowedError', "Aucun compte n'a été créé"],
    ['connexion', 'NotAllowedError', "La connexion n'a pas abouti"],
    ['recuperation', 'NotAllowedError', 'Votre code est toujours valable'],
    ['ajout', 'InvalidStateError', 'Cet appareil a déjà une passkey'],
    ['connexion', 'NotSupportedError', "n'a pas pu utiliser de passkey"],
  ] as const)('%s : traduit %s', (action, nom, message) => {
    expect(expliquer(erreur(nom), action)).toMatch(message)
  })
})

describe('supprimerCompte', () => {
  it.each([true, false])('transmet le choix de fermer ou non les sessions chez Renault (%s)', async (fermer) => {
    const api = vi.fn(async (_adresse: string, _options: RequestInit) => vide())
    vi.stubGlobal('fetch', api)
    await supprimerCompte('retro-abc234', fermer)
    const [adresse, { method, body }] = api.mock.calls[0]
    expect([method, adresse, JSON.parse(body as string)]).toEqual(['POST', '/api/compte/suppression', { compte: 'retro-abc234', fermerSessions: fermer }])
  })

  it("ne passe pas pour réussie quand l'API refuse", async () => {
    vi.stubGlobal('fetch', async () => Response.json({ detail: 'Passkey trop ancienne.' }, { status: 403 }))
    await expect(supprimerCompte('retro-abc234', true)).rejects.toThrow()
  })
})
