import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { chiffrer } from './chiffrer.test-outil'
import { cleGardee, creerCle, fermerCorrection, garderCle, oublierCle, ouvrirCorrection, enOctets, type Cle } from './cle'
import { chargerReservoir, completer, corriger } from './reservoir'

const signal = new AbortController().signal
const VU_LE = '2026-12-21T09:30:00Z'
let cle: Cle
let demandes: string[]
let carburant: string
let envois: { vuLe: string; chiffree: string | null }[]

beforeEach(async () => {
  cle = await creerCle()
  await garderCle(cle)
  demandes = []
  carburant = 'E10'
  envois = []
  const niveau = (depuis: string, jusqua: string, kilometrage: number, litres: number) =>
    ({ depuis: `2026-12-21T${depuis}:00Z`, jusqua: `2026-12-21T${jusqua}:00Z`, kilometrage, litres, autonomieKm: litres * 20 })
  const position = { chiffree: await chiffrer(cle.publique, 1, 45.75, 4.85), transmiseLe: '2026-12-21T08:57:00Z' }
  const reponses: Record<string, () => unknown> = {
    '/api/vehicules/1/reservoir': () => ({
      carburant, niveaux: [niveau('06:00', '08:55', 100, 10), niveau('09:00', '09:25', 120, 9), niveau('09:30', '09:30', 140, 38)],
      corrections: envois.slice(-1).filter((e) => e.chiffree),
    }),
    '/api/vehicules/1/releves': () => [{ depuis: '2026-12-21T09:00:00Z', jusqua: '2026-12-21T09:25:00Z', kilometrage: 120, position }],
    '/api/prix/stations': () => ({ 7: [4.8501, 45.7501, '1 rue X', 'Lyon'], 8: [4.86, 45.76, '2 rue Y', 'Lyon'] }),
    '/api/prix/2026-12-21/E10': () => ({ 7: [1800, '2026-12-21T12:00'], 8: [1900, '2026-12-21T08:00'] }), // changé après l'arrêt, à 9 h 57
    '/api/prix/2026-12-21/SP98': () => ({ 8: [1900, '2026-12-21T08:00'] }),
    '/api/prix/2026-12-20/SP98': () => ({ 7: [1700, '2026-12-20T08:00'] }),
    '/api/prix/2026-12-20/E10': () => ({ 7: [1700, '2026-12-20T08:00'] }),
  }
  vi.stubGlobal('fetch', vi.fn(async (adresse: string, options?: RequestInit) => {
    demandes.push(adresse)
    if (options?.method === 'PUT') {
      envois.push(JSON.parse(String(options.body)))
      return new Response(null, { status: 204 })
    }
    const reponse = reponses[adresse.split('?')[0]]
    return reponse ? Response.json(reponse()) : new Response('{}', { status: 404 })
  }))
})

afterEach(async () => {
  vi.unstubAllGlobals()
  await oublierCle()
})

async function lire() {
  const reservoir = await chargerReservoir(1, signal)
  return { reservoir, plein: await completer(1, reservoir.pleins[0], reservoir, signal) }
}

it("estime la station et le prix à l'heure de l'arrêt, sans dire au serveur où il a eu lieu", async () => {
  const { plein } = await lire()
  expect(plein).toMatchObject({ le: new Date('2026-12-21T08:57:00Z'), station: { id: '7' }, litres: 30, prixLitre: 1.7 })
  expect(plein.montant).toBeCloseTo(51)
  expect(plein.proches.map((s) => s.id)).toEqual(['7', '8'])
  expect(demandes.filter((d) => /45\.|4\.8|station.+7/.test(d))).toEqual([])
})

it("trouve une station qui n'a plus ce carburant à la fin de la journée", async () => {
  carburant = 'SP98'
  expect((await lire()).plein).toMatchObject({ station: { id: '7' }, prixLitre: 1.7 })
})

it('relit une correction, que le serveur reçoit fermée', async () => {
  await corriger(1, new Date(VU_LE), { station: '8', montant: 62 })
  expect(enOctets(envois[0].chiffree!)).toHaveLength(65 + 256 + 16) // TAILLE_CORRECTION, dans retro/positions.py
  const { plein } = await lire()
  expect(plein).toMatchObject({ station: { id: '8', adresse: '2 rue Y' }, litres: 30, montant: 62 })
  await corriger(1, new Date(VU_LE), { station: undefined, litres: undefined })
  expect(envois[1]).toEqual({ vuLe: new Date(VU_LE).toISOString(), chiffree: null })
})

it("n'ouvre une correction que pour son plein, sa voiture et son compte", async () => {
  const gardee = (await cleGardee())!, date = new Date(VU_LE)
  const chiffree = await fermerCorrection({ litres: 30 }, 1, date, gardee)
  expect(await ouvrirCorrection(chiffree, 1, date, gardee)).toEqual({ litres: 30 })
  expect(await ouvrirCorrection(chiffree, 2, date, gardee)).toBeNull()
  expect(await ouvrirCorrection(chiffree, 1, new Date(0), gardee)).toBeNull()
  await garderCle(await creerCle())
  expect(await ouvrirCorrection(chiffree, 1, date, (await cleGardee())!)).toBeNull()
})

it('sans la clé, montre le plein sans station ni correction possible', async () => {
  await oublierCle()
  const { reservoir, plein } = await lire()
  expect([reservoir.corrigeable, plein.station, plein.montant, plein.litres]).toEqual([false, null, null, 30])
  await expect(corriger(1, new Date(VU_LE), { litres: 3 })).rejects.toThrow()
  expect(envois).toEqual([])
})
