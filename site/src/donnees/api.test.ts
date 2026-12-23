import { afterEach, describe, expect, it, vi } from 'vitest'
import { chargerFiche, chargerReleves, chargerVehicules } from './api'

const signal = new AbortController().signal

/** Remplace le réseau : une réponse par adresse. */
function simuler(reponses: Record<string, () => Response | Promise<Response>>) {
  vi.stubGlobal('fetch', vi.fn(async (adresse: string) => reponses[adresse]()))
}

afterEach(() => vi.unstubAllGlobals())

describe('chargerVehicules', () => {
  it('donne un nom aux voitures sans modèle', async () => {
    simuler({ '/api/vehicules': () => Response.json([{ id: 3, modele: null, connecte: true }]) })
    expect(await chargerVehicules('', signal)).toEqual([{ id: 3, modele: 'Voiture 3', connecte: true }])
  })

  it.each([
    ['base', 'le collecteur n\'a encore rien enregistré', () => new Response('{}', { status: 503 })],
    ['api', 'le proxy ne joint pas l\'API', () => new Response('', { status: 500 })],
    ['api', 'une page répond à la place de l\'API', () => new Response('<!doctype html>')],
    ['api', 'le réseau est coupé', () => Promise.reject(new TypeError('Failed to fetch'))],
  ])('erreur « %s » quand %s', async (cause, _cas, reponse) => {
    simuler({ '/api/vehicules': reponse })
    await expect(chargerVehicules('', signal)).rejects.toMatchObject({ cause })
  })
})

describe('chargerFiche', () => {
  it('convertit les dates et place la longitude en premier', async () => {
    simuler({
      '/api/vehicules/1/etat': () => Response.json({
        releveLe: '2026-12-21T09:00:00Z', kilometrage: 112, autonomieKm: null, carburantL: 28,
        position: { latitude: 45.7, longitude: 4.8, transmiseLe: null },
      }),
      '/api/vehicules/1/kilometrage': () => Response.json([
        { kilometrage: 112, depuis: '2026-12-21T09:00:00Z', jusqua: '2026-12-21T09:00:00Z' },
      ]),
    })
    const fiche = await chargerFiche(1, signal)
    expect(fiche.etat).toEqual({
      releveLe: new Date('2026-12-21T09:00:00Z'), kilometrage: 112, autonomieKm: null, carburantL: 28,
      position: { coordonnees: [4.8, 45.7], transmiseLe: null },
    })
    expect(fiche.historique.at(-1)?.kilometrage).toBe(112)
  })

  it('accepte une voiture sans relevé', async () => {
    simuler({ '/api/vehicules/2/etat': () => Response.json(null), '/api/vehicules/2/kilometrage': () => Response.json([]) })
    expect(await chargerFiche(2, signal)).toEqual({ etat: null, historique: [] })
  })
})

describe('chargerReleves', () => {
  it('demande la période et garde les relevés partiels', async () => {
    const depuis = '2026-12-01T08:00:00Z', jusqua = '2026-12-01T09:00:00Z'
    simuler({
      '/api/vehicules/1/releves?depuis=2026-12-01T00:00:00.000Z': () => Response.json([
        { depuis, jusqua, kilometrage: 112, position: null },
        { depuis, jusqua, kilometrage: null, position: { latitude: 45.7, longitude: 4.8, transmiseLe: depuis } },
      ]),
    })
    const dates = { depuis: new Date(depuis), jusqua: new Date(jusqua) }
    expect(await chargerReleves(1, new Date('2026-12-01'), signal)).toEqual([
      { ...dates, kilometrage: 112, position: null },
      { ...dates, kilometrage: null, position: { coordonnees: [4.8, 45.7], transmiseLe: dates.depuis } },
    ])
  })
})
