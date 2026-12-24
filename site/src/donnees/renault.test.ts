import { afterEach, describe, expect, it, vi } from 'vitest'
import { expliquer } from './acces'
import { attendLaCollecte, cocheesAuDepart, connecterRenault, deconnecterRenault, donnerCode, type EtatRenault, type VoitureRenault } from './renault'

afterEach(() => vi.unstubAllGlobals())

const voiture = (id: number, suivi: boolean | null, transmet: boolean | null): VoitureRenault => ({ id, modele: null, suivi, transmet })

describe('cocheesAuDepart', () => {
  it('propose la première fois les voitures qui transmettent, ou dont on ne sait rien', () => {
    expect(cocheesAuDepart([voiture(1, null, true), voiture(2, null, false), voiture(3, null, null)])).toEqual([1, 3])
  })

  it('respecte ensuite le choix déjà fait', () => {
    expect(cocheesAuDepart([voiture(1, null, true), voiture(2, true, false)])).toEqual([2])
    expect(cocheesAuDepart([voiture(1, false, true), voiture(2, false, true)])).toEqual([])
  })
})

it('attend la clé au premier lancement, puis les voitures après une connexion', () => {
  const etat = { pret: true, statut: 'active', listee: false } as EtatRenault
  expect(attendLaCollecte({ ...etat, pret: false, statut: null })).toBe(true)
  expect(attendLaCollecte(etat)).toBe(true)
  expect(attendLaCollecte({ ...etat, listee: true })).toBe(false)
  expect(attendLaCollecte({ ...etat, statut: null })).toBe(false)
})

it('envoie le mot de passe tel quel, dans le corps de la demande et jamais dans son adresse', async () => {
  const api = vi.fn(async (_adresse: string, _options: RequestInit) => Response.json({}))
  vi.stubGlobal('fetch', api)
  await connecterRenault('alice@exemple.fr', ' mot de passe ')
  const [adresse, { method, body }] = api.mock.calls[0]
  expect([method, adresse]).toEqual(['POST', '/api/renault/connexion'])
  expect(JSON.parse(body as string)).toEqual({ identifiant: 'alice@exemple.fr', motDePasse: ' mot de passe ' })
})

it("retire les espaces d'un code copié depuis l'e-mail", async () => {
  const api = vi.fn(async (_adresse: string, _options: RequestInit) => Response.json({}))
  vi.stubGlobal('fetch', api)
  await donnerCode(' 482 913\n')
  expect(api.mock.calls[0][1].body).toBe('{"code":"482913"}')
})

it("montre l'explication de l'API après un refus", async () => {
  vi.stubGlobal('fetch', async () => Response.json({ detail: 'Code incorrect.' }, { status: 422 }))
  expect(expliquer(await donnerCode('000000').catch((e: unknown) => e), 'modification')).toBe('Code incorrect.')
})

it.each([true, false])('déconnecte en transmettant le choix de fermer ou non les sessions chez Renault (%s)', async (fermer) => {
  const api = vi.fn(async (_adresse: string, _options: RequestInit) => new Response(null, { status: 204 }))
  vi.stubGlobal('fetch', api)
  await deconnecterRenault('retro-abc234', fermer)
  const [adresse, { method, body }] = api.mock.calls[0]
  expect([method, adresse, JSON.parse(body as string)]).toEqual(['POST', '/api/renault/deconnexion', { compte: 'retro-abc234', fermerSessions: fermer }])
})
