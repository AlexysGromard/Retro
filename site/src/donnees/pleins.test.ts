import { describe, expect, it } from 'vitest'
import {
  aParis, arretDuPlein, choisirStation, consommation, depense, detecterPleins, lireCorrection, litresAjoutes, prixAffiche, stationsAutour,
  trouverStation, veille, type Niveau, type Prix, type Stations,
} from './pleins'
import type { Coordonnees, Releve } from './types'

const a = (heure: string) => new Date(`2026-12-21T${heure}:00Z`)
/** Relevé toutes les 5 minutes : chaque niveau dure jusqu'à 5 minutes avant le suivant. */
function niveaux(...liste: [heure: string, km: number, litres: number, autonomieKm?: number][]): Niveau[] {
  return liste.map(([heure, kilometrage, litres, autonomieKm = litres * 20], i) => ({
    depuis: a(heure), jusqua: new Date((liste[i + 1] ? a(liste[i + 1][0]) : a(heure)).getTime() - (liste[i + 1] ? 300_000 : 0)), kilometrage, litres, autonomieKm,
  }))
}
const vus = (...liste: Parameters<typeof niveaux>) =>
  detecterPleins(niveaux(...liste)).map((p) => [p.vuLe.toISOString().slice(11, 16), litresAjoutes(p)])

describe('detecterPleins', () => {
  it('reconnaît une hausse vue à l\'arrivée suivante, et ajoute ce qui a été brûlé en route', () => {
    expect(vus(['08:00', 100, 10], ['09:00', 120, 9], ['10:00', 140, 38])).toEqual([['10:00', 30]]) // 29 + 20 km à 5 L
  })

  it('reconnaît une hausse vue à la station', () => {
    expect(vus(['08:00', 100, 10], ['09:00', 120, 9], ['09:05', 120, 40], ['10:00', 140, 39])).toEqual([['09:05', 31]])
  })

  it.each([
    ['petites variations de la jauge', ['08:00', 100, 20], ['09:00', 100, 22], ['10:00', 100, 19], ['11:00', 120, 22]],
    ['valeur haute de passage', ['08:00', 100, 20], ['09:00', 100, 45], ['09:05', 100, 20]],
    ['valeur basse de passage', ['08:00', 100, 40], ['09:00', 100, 5], ['09:05', 100, 40]],
    ['valeur basse, autonomie changée entre-temps', ['08:00', 100, 40], ['09:00', 100, 5, 100], ['09:05', 100, 5, 90], ['09:10', 100, 40]],
    ['valeur haute, autonomie changée entre-temps', ['08:00', 100, 20], ['09:00', 100, 45, 900], ['09:05', 100, 45, 890], ['09:10', 100, 20]],
    ['valeurs hautes différentes', ['08:00', 100, 20], ['09:00', 100, 45], ['09:05', 100, 44], ['09:10', 100, 20]],
    ['valeurs basses différentes', ['08:00', 100, 40], ['09:00', 100, 5], ['09:05', 100, 6], ['09:10', 100, 40]],
  ] as [string, ...Parameters<typeof niveaux>][])('ignore : %s', (_cas, ...liste) => {
    expect(vus(...liste)).toEqual([])
  })

  it('réunit une hausse en plusieurs fois, sans changer sa date', () => {
    expect(vus(['08:00', 100, 9], ['09:00', 100, 11], ['09:05', 100, 25], ['09:10', 100, 40])).toEqual([['09:05', 31]])
  })

  it('compte un seul plein quand la jauge hésite', () => {
    expect(vus(['08:00', 100, 9], ['09:00', 100, 20], ['09:05', 100, 20, 390], ['09:10', 100, 40])).toEqual([['09:00', 31]])
    expect(vus(['08:00', 100, 9], ['09:00', 100, 45], ['09:05', 100, 38])).toEqual([['09:05', 29]])
    expect(vus(['08:00', 100, 12], ['09:00', 100, 5], ['09:05', 100, 40])).toEqual([['09:05', 28]])
    expect(vus(['08:00', 100, 9], ['09:00', 100, 38], ['09:05', 100, 45], ['09:10', 100, 38])).toEqual([['09:00', 29]])
  })

  it("ne prend pas pour une erreur un réservoir vidé par une longue route, puis rempli", () => {
    expect(vus(['08:00', 100, 30], ['10:30', 350, 15], ['10:35', 350, 45])).toEqual([['10:35', 30]])
  })

  it('sépare deux pleins, et garde un plein après une vraie baisse', () => {
    expect(vus(['08:00', 100, 9], ['09:00', 110, 20], ['12:00', 300, 10], ['13:00', 310, 40])).toEqual([['09:00', 12], ['13:00', 31]])
    // Réservoir vidé et resté bas : ce n'est plus une erreur de passage
    expect(vus(['08:00', 100, 40], ['09:00', 100, 5], ['10:00', 100, 40])).toEqual([['10:00', 35]])
  })

  it('garde le plein quand la voiture consomme ensuite', () => {
    expect(vus(['08:00', 100, 9], ['09:00', 110, 14], ['09:20', 125, 13], ['09:40', 140, 12])).toHaveLength(1)
  })

  it("compte sans l'autonomie ni le compteur", () => {
    const [avant, apres] = niveaux(['08:00', 100, 9], ['09:00', 120, 39])
    const plein = { vuLe: apres.depuis, finLe: apres.depuis, resteeMs: 0 }
    expect(litresAjoutes({ ...plein, avant, apres: { ...apres, autonomieKm: null } })).toBe(30)
    expect(litresAjoutes({ ...plein, avant: { ...avant, kilometrage: null }, apres })).toBe(30)
  })

  it("ne compte pas la route faite pendant que Rétro ne relevait rien : d'autres pleins ont pu y être faits", () => {
    const coupe = niveaux(['08:00', 100, 10], ['20:00', 1900, 40])
    coupe[0].jusqua = a('08:10')
    expect(detecterPleins(coupe).map(litresAjoutes)).toEqual([30])
  })

  it('ignore un compteur faux pendant un moment', () => {
    expect(vus(['08:00', 100, 10], ['09:00', 9000, 40], ['09:05', 100, 40])).toEqual([['09:00', 30]])
  })
})

describe('consommation', () => {
  const moyenne = (n: Niveau[]) => consommation(n, detecterPleins(n))

  it('ignore les pleins et les coupures', () => {
    expect(moyenne(niveaux(['08:00', 100, 30], ['10:00', 300, 20], ['11:00', 320, 45], ['14:00', 520, 35]))).toBeCloseTo(5)
    const coupe = niveaux(['08:00', 100, 30], ['10:00', 300, 20], ['14:00', 900, 20])
    coupe[1].jusqua = a('10:10')
    expect(moyenne(coupe)).toBeCloseTo(5)
  })

  it('ignore une valeur de passage, dans les deux sens', () => {
    expect(moyenne(niveaux(['08:00', 100, 30], ['10:00', 300, 20], ['10:05', 300, 45], ['10:10', 300, 20], ['12:00', 400, 15]))).toBeCloseTo(5)
  })

  it('ignore toute la hausse quand la jauge monte en plusieurs fois', () => {
    expect(moyenne(niveaux(['06:00', 100, 30], ['08:00', 300, 20], ['09:00', 300, 40], ['09:05', 300, 43], ['11:00', 400, 38]))).toBeCloseTo(5)
  })

  it.each([3000, 30])('ignore un compteur faux pendant un moment : %i km', (faux) => {
    expect(moyenne(niveaux(['08:00', 100, 30], ['10:00', 300, 20], ['10:05', faux, 20], ['10:10', 300, 20], ['12:00', 400, 15]))).toBeCloseTo(5)
  })

  it('se tait sur une courte distance', () => {
    expect(moyenne(niveaux(['08:00', 100, 30], ['10:00', 250, 22]))).toBeNull()
    expect(moyenne([])).toBeNull()
  })
})

const MAISON: Coordonnees = [4.80, 45.70], STATION: Coordonnees = [4.85, 45.75]
function releve(heure: string, fin: string, kilometrage: number | null, coordonnees: Coordonnees | null, transmise = heure): Releve {
  return { depuis: a(heure), jusqua: a(fin), kilometrage, position: coordonnees && { coordonnees, transmiseLe: a(transmise) } }
}

describe('arretDuPlein', () => {
  const chercher = (n: Niveau[], releves: Releve[]) => arretDuPlein(detecterPleins(n)[0], releves)
  const n = niveaux(['06:00', 100, 10], ['09:00', 120, 9], ['09:30', 130, 38])

  it("trouve le dernier arrêt avant la hausse", () => {
    const releves = [releve('06:00', '08:55', 100, MAISON), releve('09:00', '09:25', 120, STATION, '08:57'), releve('09:30', '09:30', 130, MAISON, '09:28')]
    expect(chercher(n, releves)).toEqual({ position: STATION, arriveeLe: a('08:57') })
  })

  it('attend la nouvelle position si le compteur est arrivé avant elle', () => {
    const releves = [releve('06:00', '08:55', 100, MAISON, '06:00'), releve('09:00', '09:00', 120, MAISON, '06:00'), releve('09:05', '09:25', 120, STATION, '08:57')]
    expect(chercher(n, releves)?.position).toEqual(STATION)
  })

  it("ne prend pas l'arrivée suivante si la jauge est en retard", () => {
    const releves = [releve('09:00', '09:20', 120, STATION, '08:57'), releve('09:25', '09:25', 120, MAISON, '09:24'), releve('09:30', '09:30', 130, MAISON, '09:24')]
    expect(chercher(n, releves)?.position).toEqual(STATION)
  })

  it('trouve aussi la station quand la jauge monte en plusieurs fois', () => {
    const lent = niveaux(['06:00', 100, 10], ['09:00', 120, 9], ['09:05', 120, 11], ['09:45', 120, 38])
    expect(chercher(lent, [releve('09:00', '09:45', 120, STATION)])?.position).toEqual(STATION)
  })

  it("ne prend pas l'arrivée suivante si la position de la station n'est jamais venue", () => {
    const tard = niveaux(['06:00', 100, 10], ['09:00', 120, 9], ['09:35', 130, 38])
    const ensuite = releve('09:30', '09:35', 130, MAISON, '09:28')
    expect(chercher(tard, [releve('09:00', '09:25', 120, null), ensuite])).toBeNull()
    expect(chercher(tard, [releve('06:00', '08:55', 100, MAISON, '06:00'), releve('09:00', '09:25', 120, MAISON, '06:00'), ensuite])).toBeNull()
  })

  it("ne se laisse pas tromper par un compteur absent ou faux pendant l'arrêt", () => {
    const [chezSoi, retour] = [releve('08:00', '08:55', 100, MAISON), releve('09:20', '09:20', 140, MAISON)]
    const absent = niveaux(['08:00', 100, 10], ['09:00', 120, 9], ['09:05', 0, 9], ['09:10', 120, 9], ['09:20', 120, 38])
    expect(chercher(absent, [chezSoi, releve('09:00', '09:00', 120, null), releve('09:05', '09:05', 0, null), releve('09:10', '09:20', 120, STATION)])?.position)
      .toEqual(STATION)
    const faux = niveaux(['08:00', 100, 10], ['09:00', 7, 9], ['09:20', 140, 38])
    expect(chercher(faux, [chezSoi, releve('09:00', '09:15', 7, STATION), retour])).toBeNull()
  })

  it('ne dit rien si la voiture est restée garée longtemps', () => {
    const nuit = niveaux(['06:00', 100, 10], ['16:00', 110, 38])
    expect(chercher(nuit, [releve('06:00', '15:55', 100, STATION)])).toBeNull()
  })

  it('ne dit rien si des relevés ont manqué, ou sans position', () => {
    const coupe = structuredClone(n)
    coupe[1].jusqua = a('08:55')
    expect(chercher(coupe, [releve('09:00', '09:00', 120, STATION)])).toBeNull()
    expect(chercher(n, [releve('09:00', '09:25', 120, null)])).toBeNull()
    expect(chercher(n, [])).toBeNull()
  })
})

describe('trouverStation', () => {
  const stations: Stations = { 1: [...STATION, 'Station', 'Lyon'], 2: [...MAISON, 'À côté de la maison', 'Lyon'] }
  const prix: Prix = { 1: [1789, '2026-12-21T06:00'], 2: [1789, '2026-12-21T06:00'] }
  const chercher = (n: Niveau[], releves: Releve[]) => {
    const { station, proches } = trouverStation(detecterPleins(n)[0], releves, stations, prix)
    return [station?.id, proches.map((s) => s.id)]
  }
  const retour = [releve('09:00', '09:25', 120, STATION, '08:57'), releve('09:30', '12:00', 130, MAISON, '09:28')]

  it('garde la station quand la jauge bouge encore le soir', () => {
    const n = niveaux(['06:00', 100, 10], ['09:00', 120, 9], ['09:30', 130, 38], ['20:00', 130, 39])
    expect(chercher(n, retour)).toEqual(['1', ['1']])
  })

  it("hésite si le premier relevé d'un autre arrêt court montre déjà le plein", () => {
    // Garée près de la station 2 à 8 h, puis vue à la station 1 avec le réservoir déjà rempli
    const n = niveaux(['08:00', 100, 10], ['09:00', 120, 38], ['09:30', 140, 37])
    expect(chercher(n, [releve('08:00', '08:55', 100, MAISON), releve('09:00', '09:25', 120, STATION, '08:55')])).toEqual([undefined, ['1', '2']])
  })

  it('ne propose que des lieux possibles si le dernier arrêt était trop long', () => {
    const n = niveaux(['01:00', 100, 10], ['09:00', 120, 38], ['09:30', 140, 37])
    expect(chercher(n, [releve('01:00', '08:55', 100, MAISON), releve('09:00', '09:25', 120, STATION, '08:55')])[0]).toBeUndefined()
  })
})

describe('stations', () => {
  const aCote = (m: number): Coordonnees => [STATION[0], STATION[1] + m / 111_195]
  const stations = (...distances: number[]): Stations =>
    Object.fromEntries(distances.map((m, i) => [String(i + 1), [...aCote(m), `${i + 1} rue X`, 'Lyon']]))
  const prix: Prix = Object.fromEntries(['1', '2', '3'].map((id) => [id, [1789, '2026-12-21T06:00']]))
  const trouver = (...distances: number[]) => choisirStation(stationsAutour([STATION], stations(...distances), prix))?.id

  it('prend la plus proche, si elle est assez près et sans rivale', () => {
    expect([trouver(150, 60), trouver(60, 100), trouver(250), trouver(180, 220), trouver()]).toEqual(['2', undefined, undefined, '1', undefined])
  })

  it('ignore une station qui ne vend pas ce carburant', () => {
    const trois = { ...stations(60, 80), 9: [...aCote(10), 'x', 'y'] } as Stations
    expect(stationsAutour([STATION], trois, prix).map((s) => s.id)).toEqual(['1', '2'])
  })

  it('propose celles qui entourent chaque lieu, de la plus proche à la plus éloignée', () => {
    expect(stationsAutour([MAISON, STATION], stations(4000, 100, 9000), prix).map((s) => s.id)).toEqual(['2', '1'])
  })
})

describe('prixAffiche', () => {
  const jour: Prix = { 1: [1800, '2026-12-21T10:00'] }, avant: Prix = { 1: [1700, '2026-12-19T07:00'] }

  it("prend le prix de la veille si celui du jour a changé après l'arrêt", () => {
    expect(aParis(a('09:30'))).toBe('2026-12-21T10:30')
    expect(prixAffiche('1', a('09:30'), jour, avant)).toBe(1.8)
    expect(prixAffiche('1', a('08:30'), jour, avant)).toBe(1.7)
  })

  it('ne donne pas un prix périmé', () => {
    expect(prixAffiche('1', a('09:30'), { 1: [null, '2026-08-01T10:00'] }, null)).toBeNull()
  })

  it('se contente de ce qui est connu', () => {
    expect([prixAffiche('1', a('08:30'), jour, null), prixAffiche('1', a('08:30'), null, avant), prixAffiche('2', a('08:30'), jour, avant)])
      .toEqual([1.8, 1.7, null])
    expect([veille('2026-03-01'), veille('2027-01-01')]).toEqual(['2026-02-28', '2026-12-31'])
  })
})

describe('corrections', () => {
  it('remplacent les estimations une par une', () => {
    expect(depense(30, 1.8, {})).toEqual({ litres: 30, prixLitre: 1.8, montant: 54 })
    expect(depense(30, 1.8, { litres: 32.5 }).montant).toBeCloseTo(58.5)
    expect(depense(30, null, { litres: 32, montant: 64 })).toEqual({ litres: 32, prixLitre: 2, montant: 64 })
    expect(depense(30, null, {})).toEqual({ litres: 30, prixLitre: null, montant: null })
  })

  it('illisibles, ne changent rien', () => {
    for (const lue of [null, 'texte', { litres: -1, montant: '12', station: 3 }, { litres: 0 }]) {
      expect(lireCorrection(lue)).toEqual({ station: undefined, litres: undefined, montant: undefined })
    }
  })
})
