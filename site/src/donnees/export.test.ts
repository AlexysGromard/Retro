import { afterEach, describe, expect, it, vi } from 'vitest'
import { chiffrer } from './chiffrer.test-outil'
import { chargerAnciens, chargerFiche } from './api'
import { creerCle, garderCle, oublierCle } from './cle'
import { ecrireFichiers, preparerExport, type VoitureExportee } from './export'
import { reconstituer } from './trajets'
import type { ReleveComplet, Trajet } from './types'

const signal = new AbortController().signal

const releve = (depuis: string, jusqua: string, kilometrage: number | null, position?: [number, number], reste: Partial<ReleveComplet> = {}): ReleveComplet => ({
  depuis: new Date(depuis), jusqua: new Date(jusqua), kilometrage, autonomieKm: null, carburantL: null, positionFermee: false,
  position: position ? { coordonnees: position, transmiseLe: null } : null, ...reste,
})
const CLIO: VoitureExportee = {
  nom: 'Clio',
  releves: [
    releve('2026-12-21T07:00:00Z', '2026-12-21T08:00:00Z', 1000.5, [4.8467, -45.7485], { autonomieKm: 540, carburantL: 30.25 }),
    releve('2026-12-21T08:30:00Z', '2026-12-21T09:30:00Z', 1012.5, [4.8722, -45.7835]),
    releve('2026-12-21T09:35:00Z', '2026-12-21T09:35:00Z', null),
  ],
}
const lignes = async (blob: Blob) => (await blob.text()).split('\r\n')

describe('ecrireFichiers', () => {
  afterEach(() => { vi.restoreAllMocks() })

  it('écrit des relevés lisibles par un tableur français', async () => {
    const { releves } = await ecrireFichiers([CLIO], new Date('2026-12-25T10:00:00Z'))
    // Sans cette marque, Excel lit mal les accents
    expect([...new Uint8Array(await releves.arrayBuffer()).slice(0, 3)]).toEqual([0xef, 0xbb, 0xbf])
    expect(await lignes(releves)).toEqual([
      'Voiture;Début;Fuseau du début;Fin;Fuseau de la fin;Kilométrage (km);Autonomie (km);Carburant (L);Latitude (°);Longitude (°);Position envoyée par la voiture;Fuseau de la position',
      'Clio;2026-12-21 08:00:00;UTC+01:00;2026-12-21 09:00:00;UTC+01:00;1000,5;540;30,25;-45,7485;4,8467;;',
      'Clio;2026-12-21 09:30:00;UTC+01:00;2026-12-21 10:30:00;UTC+01:00;1012,5;;;-45,7835;4,8722;;',
      'Clio;2026-12-21 10:35:00;UTC+01:00;2026-12-21 10:35:00;UTC+01:00;;;;;;;',
      '',
    ])
  })

  it('écrit les mêmes trajets que le site', async () => {
    const { trajets, json } = await ecrireFichiers([CLIO], new Date('2026-12-25T10:00:00Z'))
    const [trajet, ...autres] = reconstituer(CLIO.releves).trajets
    expect(autres).toEqual([])
    const [entete, ligne, fin] = await lignes(trajets)
    expect(entete.split(';').slice(0, 6)).toEqual(['Voiture', 'Départ', 'Fuseau du départ', 'Départ approximatif', 'Arrivée', "Fuseau de l'arrivée"])
    expect(ligne).toBe('Clio;2026-12-21 09:00:00;UTC+01:00;non;2026-12-21 09:30:00;UTC+01:00;12;-45,7485;4,8467;-45,7835;4,8722;non;non;non')
    expect(fin).toBe('')
    const lu = JSON.parse(await json.text())
    expect(lu.voitures[0].trajets).toEqual([{
      depart: '2026-12-21T09:00:00+01:00', departApproximatif: trajet.departApproximatif, arrivee: '2026-12-21T09:30:00+01:00', distanceKm: 12,
      lieuDepart: { latitude: -45.7485, longitude: 4.8467 }, lieuArrivee: { latitude: -45.7835, longitude: 4.8722 },
      allerRetour: false, donneesManquantes: false, provisoire: false,
    }])
  })

  it('écrit un JSON daté, avec ses unités et tous les relevés', async () => {
    const lu = JSON.parse(await (await ecrireFichiers([CLIO], new Date('2026-07-01T10:00:00Z'))).json.text())
    expect(lu).toMatchObject({ creeLe: '2026-07-01T12:00:00+02:00', fuseauHoraire: 'Europe/Paris', unites: { kilometrage: 'km', carburant: 'L' } })
    expect(lu.voitures[0].releves).toHaveLength(3)
    expect(lu.voitures[0].releves[0]).toEqual({
      debut: '2026-12-21T08:00:00+01:00', fin: '2026-12-21T09:00:00+01:00', kilometrage: 1000.5, autonomie: 540, carburant: 30.25,
      position: { latitude: -45.7485, longitude: 4.8467, envoyeeLe: null },
    })
    expect(lu.voitures[0].releves[2]).toMatchObject({ kilometrage: null, position: null })
  })

  it("distingue les deux passages de la même heure, au changement d'heure", async () => {
    const releves = [releve('2026-10-25T00:30:00Z', '2026-10-25T01:30:00Z', 1)]
    const [, ligne] = await lignes((await ecrireFichiers([{ nom: 'Clio', releves }], new Date())).releves)
    expect(ligne).toContain('2026-10-25 02:30:00;UTC+02:00;2026-10-25 02:30:00;UTC+01:00')
  })

  it("indique un fuseau en retard, ou d'une demi-heure", async () => {
    vi.spyOn(Date.prototype, 'getTimezoneOffset').mockReturnValue(210)
    const { releves, json } = await ecrireFichiers([CLIO], new Date())
    expect((await lignes(releves))[1]).toContain(';UTC-03:30;')
    expect(JSON.parse(await json.text()).creeLe).toMatch(/-03:30$/)
  })

  it('écrit toutes les lignes d\'un long historique', async () => {
    const debut = Date.parse('2026-12-01T00:00:00Z')
    const longs = Array.from({ length: 4500 }, (_, i) => {
      const date = new Date(debut + i * 60_000).toISOString()
      return releve(date, date, i + 1)
    })
    const { releves, json } = await ecrireFichiers([{ nom: 'Clio', releves: longs }], new Date())
    const attendus = longs.map((r) => r.kilometrage)
    expect((await lignes(releves)).slice(1, -1).map((l) => Number(l.split(';')[5]))).toEqual(attendus)
    const lu = JSON.parse(await json.text()) as { voitures: { releves: ReleveComplet[] }[] }
    expect(lu.voitures[0].releves.map((r) => r.kilometrage)).toEqual(attendus)
  })

  it("n'écrit ni formule ni colonne en trop à cause d'un nom de voiture", async () => {
    const noms = ['=1+1', 'Clio; "Sport"', '@SOMME(A1)']
    const { releves } = await ecrireFichiers(noms.map((nom) => ({ nom, releves: [releve('2026-12-21T07:00:00Z', '2026-12-21T07:00:00Z', 1)] })), new Date())
    expect((await lignes(releves)).slice(1, 4).map((l) => l.split(';2026-')[0])).toEqual(["'=1+1", '"Clio; ""Sport"""', "'@SOMME(A1)"])
  })
})

describe('preparerExport', () => {
  interface Ligne { depuis: string; jusqua: string; kilometrage: number; position: { chiffree: string; transmiseLe: null } | null; autonomieKm: null; carburantL: null }

  /** Se comporte comme l'API : bornes comprises, avec le dernier relevé d'avant et le premier d'après */
  function serveur(parVoiture: Record<number, Ligne[]>, compte = () => 'retro-a') {
    const demandes: string[] = []
    vi.stubGlobal('fetch', async (adresse: string) => {
      const url = new URL(adresse, 'http://localhost')
      demandes.push(adresse)
      if (url.pathname === '/api/compte') return Response.json({ identifiant: compte(), positions: 'protegees', publique: null })
      if (url.pathname === '/api/vehicules') return Response.json(Object.keys(parVoiture).map((id) => ({ id: Number(id), modele: 'Clio', connecte: true, image: false })))
      const lignes = parVoiture[Number(url.pathname.split('/')[3])]
      if (url.pathname.endsWith('/etat')) return Response.json(null)
      if (url.pathname.endsWith('/kilometrage')) return Response.json([])
      const [depuis, jusqua] = ['depuis', 'jusqua'].map((nom) => url.searchParams.get(nom))
      const debut = Date.parse(depuis!), fin = jusqua ? Date.parse(jusqua) : Infinity
      const dedans = lignes.filter((l) => Date.parse(l.depuis) >= debut && Date.parse(l.depuis) <= fin)
      const avant = lignes.filter((l) => Date.parse(l.depuis) <= debut).slice(-1).filter((l) => !dedans.includes(l))
      return Response.json([...avant, ...dedans, ...lignes.filter((l) => Date.parse(l.depuis) > fin).slice(0, 1)])
    })
    return demandes
  }
  const ligne = (date: Date, kilometrage: number, chiffree?: string): Ligne =>
    ({ depuis: date.toISOString(), jusqua: date.toISOString(), kilometrage, position: chiffree ? { chiffree, transmiseLe: null } : null, autonomieKm: null, carburantL: null })

  afterEach(async () => {
    vi.unstubAllGlobals()
    vi.useRealTimers()
    await oublierCle()
  })

  it('lit chaque relevé une seule fois, même après des mois sans rien', async () => {
    vi.useFakeTimers({ now: new Date('2026-12-25T10:00:00Z'), toFake: ['Date'] })
    const dates = [
      ...Array.from({ length: 200 }, (_, i) => new Date(Date.UTC(2026, 11, 25, 9 - i * 7))),
      // Minuit à Paris, là où deux lots se touchent, puis deux relevés à la même seconde
      ...Array.from({ length: 90 }, (_, i) => new Date(2026, 11, 25 - i)),
      new Date('2023-02-01T08:00:00Z'), new Date('2023-02-01T08:00:00Z'), new Date('2021-07-14T08:00:00Z'),
      new Date('2026-12-26T08:00:00Z'), // horloge du serveur en avance
    ].sort((a, b) => a.getTime() - b.getTime())
    const demandes = serveur({ 1: dates.map((d, i) => ligne(d, i + 1)), 2: [ligne(dates[0], 5)], 3: [] })
    const lus: number[] = []
    const { voitures } = await preparerExport('retro-a', signal, (n) => lus.push(n))
    expect(voitures.map((v) => v.nom)).toEqual(['Clio', 'Clio (2)', 'Clio (3)'])
    expect(voitures[0].releves.map((r) => r.kilometrage)).toEqual(dates.map((_, i) => i + 1))
    expect(voitures[1].releves).toHaveLength(1)
    expect(lus.at(-1)).toBe(dates.length + 1)
    expect(demandes.length).toBeLessThan(20) // les années vides ne sont pas parcourues mois par mois
  })

  it('donne les mêmes trajets que les pages du site', async () => {
    vi.useFakeTimers({ now: new Date('2026-12-25T10:00:00Z'), toFake: ['Date'] })
    const cle = await creerCle()
    await garderCle(cle)
    // Un trajet de 10 km toutes les 37 heures pendant quatre mois : certains touchent deux lots
    const debut = Date.UTC(2026, 7, 25), heure = 3_600_000
    const releves = await Promise.all(Array.from({ length: 78 }, async (_, i): Promise<Ligne> => ({
      ...ligne(new Date(debut + i * 37 * heure), 1000 + i * 10, await chiffrer(cle.publique, 1, i % 2 ? 45.7 : 45.8, 4.8)),
      jusqua: new Date(debut + ((i + 1) * 37 - 0.5) * heure).toISOString(),
    })))
    serveur({ 1: releves })
    const fiche = await chargerFiche(1, signal)
    let anciens: Trajet[] = []
    for await (anciens of chargerAnciens(1, new Date(2026, 7, 1), fiche.trajetsDepuis, signal));
    const duSite = [...anciens, ...fiche.trajets.filter((t) => t.fin >= fiche.trajetsDepuis)]
    expect(duSite).toHaveLength(77)

    const { voitures } = await preparerExport('retro-a', signal, () => undefined)
    const { trajets } = await ecrireFichiers(voitures, new Date())
    expect(reconstituer(voitures[0].releves).trajets).toEqual(duSite)
    expect(await lignes(trajets)).toHaveLength(duSite.length + 2) // l'en-tête et la fin du fichier
  })

  it('laisse la page répondre pendant une longue lecture', async () => {
    const lire = async (nombre: number) => {
      serveur({ 1: Array.from({ length: nombre }, (_, i) => ligne(new Date(Date.now() - (nombre - i) * 60_000), i + 1)) })
      const { port1, port2 } = new MessageChannel()
      let tours = 0
      port1.onmessage = () => { tours++; port2.postMessage(null) }
      port2.postMessage(null)
      const { voitures } = await preparerExport('retro-a', signal, () => undefined)
      port1.close()
      expect(voitures[0].releves).toHaveLength(nombre)
      return tours
    }
    expect(await lire(10_000) - await lire(10)).toBeGreaterThan(20)
  })

  it('compte les positions que cette passkey ne peut pas ouvrir', async () => {
    const [mienne, autre] = [await creerCle(), await creerCle()]
    await garderCle(mienne)
    const dates = [1, 2, 3].map((j) => new Date(Date.UTC(2026, 11, j)))
    serveur({ 1: [
      ligne(dates[0], 1, await chiffrer(mienne.publique, 1, 45.7, 4.8)), ligne(dates[1], 2, await chiffrer(autre.publique, 1, 45.7, 4.8)), ligne(dates[2], 3),
    ] })
    const { voitures, fermees } = await preparerExport('retro-a', signal, () => undefined)
    expect(fermees).toBe(1)
    expect(voitures[0].releves.map((r) => r.position?.coordonnees)).toEqual([[4.8, 45.7], undefined, undefined])
  })

  it.each([
    ['la passkey a ouvert un autre compte', () => 'retro-b'],
    ['un autre onglet change de compte pendant la lecture', (() => { let n = 0; return () => (n++ ? 'retro-b' : 'retro-a') })()],
  ])('refuse quand %s', async (_cas, compte) => {
    serveur({ 1: [ligne(new Date(), 1)] }, compte)
    await expect(preparerExport('retro-a', signal, () => undefined)).rejects.toThrow('autre compte')
  })

  it("s'arrête dès l'annulation", async () => {
    serveur({ 1: [ligne(new Date(), 1)] })
    const arret = new AbortController()
    arret.abort()
    await expect(preparerExport('retro-a', arret.signal, () => undefined)).rejects.toThrow('aborted')
  })

  it("échoue plutôt que de donner un fichier incomplet", async () => {
    serveur({ 1: [ligne(new Date(), 1)] })
    const normal = fetch
    vi.stubGlobal('fetch', async (adresse: string) => (adresse.includes('/releves') ? new Response('', { status: 500 }) : normal(adresse)))
    await expect(preparerExport('retro-a', signal, () => undefined)).rejects.toThrow()
  })
})
