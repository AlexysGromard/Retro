import { afterEach, describe, expect, it, vi } from 'vitest'
import { chargerFiche, chargerVehicules, ErreurApi } from './api'
import { creerCle, garderCle, oublierCle, type Cle } from './cle'
import { chiffrer } from './chiffrer.test-outil'

const signal = new AbortController().signal

/** Remplace le réseau : une réponse par adresse, sans compter ses paramètres. */
function simuler(reponses: Record<string, () => Response | Promise<Response>>) {
  vi.stubGlobal('fetch', vi.fn(async (adresse: string) => reponses[adresse.split('?')[0]]()))
}

afterEach(async () => {
  vi.unstubAllGlobals()
  await oublierCle()
})

describe('chargerVehicules', () => {
  it('donne un nom aux voitures sans modèle', async () => {
    simuler({ '/api/vehicules': () => Response.json([{ id: 3, modele: null, connecte: true, image: false }]) })
    expect(await chargerVehicules('', signal)).toEqual([{ id: 3, modele: 'Voiture 3', connecte: true, image: false }])
  })

  it.each([
    ['le proxy ne joint pas l\'API', () => new Response('', { status: 500 })],
    ['une page répond à la place de l\'API', () => new Response('<!doctype html>')],
    ['le réseau est coupé', () => Promise.reject(new TypeError('Failed to fetch'))],
  ])('erreur quand %s', async (_cas, reponse) => {
    simuler({ '/api/vehicules': reponse })
    await expect(chargerVehicules('', signal)).rejects.toBeInstanceOf(ErreurApi)
  })
})

describe('chargerFiche', () => {
  /** Clio garée à 45,8 puis à 45,7 : ses positions sont chiffrées comme le fait le serveur */
  async function simulerClio(cle: Cle) {
    const position = async (latitude: number, transmiseLe: string | null) => ({ chiffree: await chiffrer(cle.publique, 1, latitude, 4.8), transmiseLe })
    const releve = async (depuis: string, jusqua: string, kilometrage: number | null, latitude: number | null, transmiseLe: string | null) =>
      ({ depuis, jusqua, kilometrage, position: latitude && await position(latitude, transmiseLe) })
    const actuelle = await position(45.7, null)
    const releves = await Promise.all([
      releve('2026-12-21T07:00:00Z', '2026-12-21T08:00:00Z', 100, 45.8, null),
      releve('2026-12-21T08:20:00Z', '2026-12-21T08:20:00Z', 112, null, null),
      releve('2026-12-21T08:30:00Z', '2026-12-21T09:00:00Z', 112, 45.7, '2026-12-21T08:17:00Z'),
    ])
    simuler({
      '/api/vehicules/1/etat': () => Response.json({
        releveLe: '2026-12-21T09:00:00Z', kilometrage: 112, autonomieKm: null, carburantL: 28,
        position: actuelle,
      }),
      '/api/vehicules/1/kilometrage': () => Response.json([
        { kilometrage: 112, depuis: '2026-12-21T09:00:00Z', jusqua: '2026-12-21T09:00:00Z' },
      ]),
      '/api/vehicules/1/releves': () => Response.json(releves),
    })
  }

  it("sans la clé, montre tout sauf les positions et les trajets", async () => {
    await simulerClio(await creerCle())
    for (const cle of [undefined, await creerCle()]) { // aucune, puis celle d'un autre compte
      if (cle) await garderCle(cle)
      const fiche = await chargerFiche(1, signal)
      expect(fiche.etat).toMatchObject({ kilometrage: 112, position: null })
      expect(fiche.historique.at(-1)?.kilometrage).toBe(112)
      expect([fiche.positionFermee, fiche.trajets]).toEqual([true, []])
    }
  })

  it("déchiffre les positions, convertit les dates et reconstitue les trajets", async () => {
    const cle = await creerCle()
    await garderCle(cle)
    await simulerClio(cle)
    vi.useFakeTimers({ now: new Date('2026-12-21T09:05:00Z'), toFake: ['Date'] })
    const fiche = await chargerFiche(1, signal)
    vi.useRealTimers()
    expect(fiche.etat).toEqual({
      releveLe: new Date('2026-12-21T09:00:00Z'), kilometrage: 112, autonomieKm: null, carburantL: 28,
      position: { coordonnees: [4.8, 45.7], transmiseLe: null },
    })
    expect(fiche.positionFermee).toBe(false)
    expect(fiche.historique.at(-1)?.kilometrage).toBe(112)
    expect(fiche.trajets).toMatchObject([{ depart: [4.8, 45.8], arrivee: [4.8, 45.7], distanceKm: 12 }])
    expect(fiche.gareeDepuis).toEqual(new Date('2026-12-21T08:17:00Z'))
    expect(fetch).toHaveBeenCalledWith('/api/vehicules/1/releves?depuis=2026-11-21T09:05:00.000Z', expect.anything())
  })

  it('accepte une voiture sans relevé', async () => {
    simuler({
      '/api/vehicules/2/etat': () => Response.json(null),
      '/api/vehicules/2/kilometrage': () => Response.json([]),
      '/api/vehicules/2/releves': () => Response.json([]),
    })
    expect(await chargerFiche(2, signal)).toEqual({ etat: null, historique: [], trajets: [], gareeDepuis: null, positionFermee: false })
  })
})
