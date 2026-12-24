import { afterEach, describe, expect, it, vi } from 'vitest'
import { chargerAnciens, chargerFiche, chargerVehicules, ErreurApi } from './api'
import { creerCle, garderCle, oublierCle, type Cle } from './cle'
import { chiffrer } from './chiffrer.test-outil'
import { reconstituer } from './trajets'
import type { Coordonnees, Releve, Trajet } from './types'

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
    expect(fetch).toHaveBeenCalledWith('/api/vehicules/1/releves?depuis=2026-11-19T23:00:00.000Z', expect.anything())
  })

  it('accepte une voiture sans relevé', async () => {
    simuler({
      '/api/vehicules/2/etat': () => Response.json(null),
      '/api/vehicules/2/kilometrage': () => Response.json([]),
      '/api/vehicules/2/releves': () => Response.json([]),
    })
    expect(await chargerFiche(2, signal)).toEqual({ etat: null, historique: [], trajets: [], trajetsDepuis: expect.any(Date), gareeDepuis: null, positionFermee: false })
  })
})

describe('chargerAnciens', () => {
  const LIEUX: Coordonnees[] = [[4.80, 45.70], [4.90, 45.75], [4.85, 45.80]]
  const HEURE = 3_600_000

  /** Cinq mois de trajets inventés, de jour comme de nuit, avec des arrêts courts et des coupures. */
  function inventer(): Releve[] {
    let graine = 11, km = 1000, lieu = 0
    const hasard = (n: number) => (graine = (graine * 16807) % 2147483647) % n
    const releves: Releve[] = []
    let t = new Date(2026, 5, 1).getTime()
    while (t < new Date(2026, 10, 1).getTime()) {
      const repos = hasard(20) === 0 ? hasard(120) * HEURE : (5 + hasard(900)) * 60_000
      const muet = hasard(12) // parfois, Renault ne donne pas le compteur ou la position
      releves.push({
        depuis: new Date(t), jusqua: new Date(t + repos), kilometrage: muet === 1 ? null : km,
        position: muet === 2 ? null : { coordonnees: LIEUX[lieu], transmiseLe: new Date(t - 60_000) },
      })
      km += 1 + hasard(30)
      lieu = (lieu + 1 + hasard(2)) % 3
      t += repos + (hasard(15) === 0 ? 5 * HEURE : (10 + hasard(40)) * 60_000)
    }
    return releves
  }

  /** Répond comme retro/api.py : bornes comprises, avec le dernier état connu avant et le premier après. */
  async function servir(releves: Releve[]) {
    const cle = await creerCle()
    await garderCle(cle)
    const chiffres = await Promise.all(LIEUX.map(([lon, lat]) => chiffrer(cle.publique, 1, lat, lon)))
    const demandes: number[] = []
    vi.stubGlobal('fetch', vi.fn(async (adresse: string) => {
      const p = new URL(adresse, 'http://localhost').searchParams
      const depuis = new Date(p.get('depuis')!), jusqua = new Date(p.get('jusqua')!)
      const connus: ((r: Releve) => boolean)[] = [() => true, (r) => r.kilometrage !== null, (r) => r.position !== null]
      const lus = releves.filter((r) => (r.depuis >= depuis && r.depuis <= jusqua) || connus.some((connu) =>
        r === releves.findLast((x) => x.depuis <= depuis && connu(x)) || r === releves.find((x) => x.depuis > jusqua && connu(x))))
      demandes.push(lus.length)
      return Response.json(lus.map((r) => ({
        ...r, position: r.position && { chiffree: chiffres[LIEUX.indexOf(r.position.coordonnees)], transmiseLe: r.position.transmiseLe },
      })))
    }))
    return demandes
  }

  const tout = async (lots: AsyncGenerator<Trajet[]>) => {
    const etapes: Trajet[][] = []
    for await (const trajets of lots) etapes.push(trajets)
    return etapes
  }

  it('donne les mêmes trajets que si tout était lu, sans en couper ni en répéter', async () => {
    const releves = inventer(), attendus = reconstituer(releves).trajets
    await servir(releves)
    for (const [debut, fin] of [[new Date(2026, 8, 7), new Date(2026, 8, 8)], [new Date(2026, 6, 1), new Date(2026, 7, 1)], [new Date(2026, 4, 1), new Date(2026, 9, 20)]]) {
      const etapes = await tout(chargerAnciens(1, debut, fin, signal))
      const voulus = attendus.filter((t) => t.fin >= debut && t.fin < fin)
      expect(voulus.length).toBeGreaterThan(0)
      expect(etapes.at(-1)).toEqual(voulus)
      // Chaque étape ajoute des trajets plus anciens, sans changer les précédents
      for (const etape of etapes) expect(etape).toEqual(voulus.slice(voulus.length - etape.length))
    }
  })

  /** Un jour de septembre, à cette heure */
  const a = (j: number, h: number, m = 0) => new Date(2026, 8, j, h, m)
  const garee = (depuis: Date, jusqua: Date, kilometrage: number, lieu: number | null, transmiseLe: Date | null): Releve =>
    ({ depuis, jusqua, kilometrage, position: lieu === null ? null : { coordonnees: LIEUX[lieu], transmiseLe } })

  it.each<[string, Releve[]]>([
    ["les relevés s'arrêtent des jours après l'arrivée", [
      garee(a(1, 8), a(7, 7), 100, 0, a(1, 7)), garee(a(10, 8), a(12, 8), 120, 1, a(7, 9))]],
    ["ils s'arrêtent juste après l'arrivée", [
      garee(a(1, 8), a(7, 7), 100, 0, a(1, 7)), garee(a(7, 9, 5), a(7, 9, 5), 120, 1, a(7, 9)), garee(a(10, 8), a(12, 8), 120, 1, a(10, 7))]],
    ["deux relevés portent la même heure", [
      garee(a(1, 8), a(7, 7), 100, 0, a(1, 7)), garee(a(7, 9), a(7, 9), 120, 0, a(1, 7)), garee(a(7, 9), a(12, 8), 120, 1, a(7, 8, 58))]],
    ["la position manquait depuis des jours", [
      garee(a(1, 8), a(3, 7), 100, 0, a(1, 7)), garee(a(3, 7, 5), a(7, 7), 100, null, null), garee(a(7, 9), a(12, 8), 120, 1, a(7, 8, 58))]],
  ])('retrouve un trajet quand %s', async (_quoi, releves) => {
    await servir(releves)
    const attendus = reconstituer(releves).trajets
    expect(attendus).toMatchObject([{ distanceKm: 20, provisoire: false }])
    expect((await tout(chargerAnciens(1, a(7, 0), a(8, 0), signal))).at(-1)).toEqual(attendus)
  })

  it('lit une longue période par lots, la plus récente en premier', async () => {
    const releves = inventer(), demandes = await servir(releves)
    const etapes = await tout(chargerAnciens(1, new Date(2026, 5, 1), new Date(2026, 9, 20), signal))
    expect(etapes).toHaveLength(5)
    expect(Math.max(...demandes)).toBeLessThan(releves.length / 3)
    expect(etapes[0][0].fin.getTime()).toBeGreaterThan(new Date(2026, 8, 18).getTime())
  })

  it("s'arrête à la première erreur, en laissant ce qui est déjà lu", async () => {
    await servir(inventer())
    const lots = chargerAnciens(1, new Date(2026, 5, 1), new Date(2026, 9, 20), signal)
    expect((await lots.next()).value!.length).toBeGreaterThan(0)
    vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 500 })))
    await expect(lots.next()).rejects.toBeInstanceOf(ErreurApi)
  })
})
