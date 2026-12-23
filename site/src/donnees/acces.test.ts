import { startAuthentication, startRegistration, WebAuthnAbortService } from '@simplewebauthn/browser'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { expliquer, ouvrirSession, type Action } from './acces'

vi.mock('@simplewebauthn/browser', () => ({
  startAuthentication: vi.fn(), startRegistration: vi.fn(), WebAuthnAbortService: { cancelCeremony: vi.fn() },
}))

const erreur = (name: string) => Object.assign(new Error('Message technique en anglais'), { name })
const vide = () => new Response(null, { status: 204 })

afterEach(() => {
  vi.unstubAllGlobals()
  vi.resetAllMocks()
})

describe('ouvrirSession', () => {
  it.each([['inscription', startRegistration], ['connexion', startAuthentication]] as const)(
    "%s : transmet les options de l'API à l'appareil, puis sa passkey à l'API", async (action, appareil) => {
      const api = vi.fn().mockResolvedValueOnce(Response.json({ challenge: 'abc' })).mockResolvedValueOnce(vide())
      vi.stubGlobal('fetch', api)
      vi.mocked(appareil as () => Promise<unknown>).mockResolvedValue({ id: 'passkey' })
      await ouvrirSession(action, new AbortController().signal)
      expect(appareil).toHaveBeenCalledWith({ optionsJSON: { challenge: 'abc' } })
      expect(api.mock.calls.map(([adresse, { method, body }]) => [method, adresse, body])).toEqual([
        ['POST', `/api/${action}/options`, undefined],
        ['POST', `/api/${action}`, '{"id":"passkey"}'],
      ])
    })

  it("n'ouvre pas la fenêtre de l'appareil si l'on annule pendant que l'API répond", async () => {
    const essai = new AbortController()
    vi.stubGlobal('fetch', async () => { essai.abort(); return Response.json({}) })
    await expect(ouvrirSession('inscription', essai.signal)).rejects.toThrow()
    expect(startRegistration).not.toHaveBeenCalled()
  })

  it("ferme la fenêtre de l'appareil et n'envoie rien si l'on annule ensuite", async () => {
    const essai = new AbortController()
    const api = vi.fn(async () => Response.json({}))
    vi.stubGlobal('fetch', api)
    vi.mocked(startRegistration).mockImplementation(async () => { essai.abort(); return {} as never })
    await expect(ouvrirSession('inscription', essai.signal)).rejects.toThrow()
    expect(WebAuthnAbortService.cancelCeremony).toHaveBeenCalledOnce()
    expect(api).toHaveBeenCalledOnce()
  })
})

/** Message montré quand l'API donne cette réponse. */
async function apresReponse(reponse: () => Promise<Response>, action: Action = 'connexion') {
  vi.stubGlobal('fetch', vi.fn(reponse))
  return ouvrirSession(action, new AbortController().signal).then(() => 'aucune erreur', (e: unknown) => expliquer(e, action))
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
    ['connexion', 'NotSupportedError', "n'a pas pu utiliser de passkey"],
  ] as const)('%s : traduit %s', (action, nom, message) => {
    expect(expliquer(erreur(nom), action)).toMatch(message)
  })
})
