import { describe, expect, it } from 'vitest'
import { dureeProbableMs, reconstituer } from './trajets'
import type { Coordonnees, Releve } from './types'

// Lieux inventés, à plusieurs kilomètres les uns des autres
const MAISON: Coordonnees = [4.80, 45.70]
const TRAVAIL: Coordonnees = [4.90, 45.75]
const MARCHE: Coordonnees = [4.85, 45.80]
const EN_ROUTE: Coordonnees = [4.84, 45.72]
/** À environ 400 m de la maison */
const VOISIN: Coordonnees = [4.805, 45.70]

/** « 8:10 », ou « 32:10 » pour 8 h 10 le lendemain */
const a = (heure: string) => {
  const [h, m] = heure.split(':').map(Number)
  return new Date(Date.UTC(2026, 11, 1, h, m))
}

/** Relevé vu de `depuis` à `jusqua`, avec la date GPS donnée par la voiture */
const releve = (depuis: string, jusqua: string, kilometrage: number | null, lieu: Coordonnees | null, gps?: string): Releve => ({
  depuis: a(depuis), jusqua: a(jusqua), kilometrage,
  position: lieu && { coordonnees: lieu, transmiseLe: gps ? a(gps) : null },
})

const depart = releve('6:00', '8:00', 100, MAISON, '5:50')

const detecterTrajets = (releves: Releve[]) => reconstituer(releves).trajets

/** Résumé court d'un trajet : de, vers, début, fin, distance */
const resume = (releves: Releve[]) => detecterTrajets(releves).map((t) => [
  t.depart, t.arrivee, t.debut.toISOString().slice(11, 16), t.fin.toISOString().slice(11, 16), t.distanceKm,
])

/** Heure de départ estimée pour cette arrivée et cette distance */
const departPour = (arrivee: string, km: number) => new Date(a(arrivee).getTime() - dureeProbableMs(km))

describe('dureeProbableMs', () => {
  it.each([[0, 0], [2, 4], [10, 20], [50, 57], [200, 147]])('%i km : %i min', (km, minutes) => {
    expect(Math.round(dureeProbableMs(km) / 60_000)).toBe(minutes)
  })
})

describe('detecterTrajets', () => {
  it('trouve un trajet, daté par la position GPS plutôt que par le relevé', () => {
    expect(detecterTrajets([depart, releve('8:20', '12:00', 112, TRAVAIL, '8:17')])).toEqual([{
      id: '2026-12-01T08:00:00.000Z', debut: a('8:00'), fin: a('8:17'), depart: MAISON, arrivee: TRAVAIL,
      distanceKm: 12, allerRetour: false, departApproximatif: false, coupure: false, provisoire: false,
    }])
  })

  it('sépare deux trajets quand la voiture est restée garée entre les deux', () => {
    expect(resume([depart, releve('8:20', '8:20', 112, TRAVAIL, '8:08'), releve('8:40', '9:00', 120, MARCHE, '8:36')])).toEqual([
      [MAISON, TRAVAIL, '08:00', '08:08', 12],
      [TRAVAIL, MARCHE, '08:20', '08:36', 8],
    ])
  })

  it('sépare deux trajets même pour un arrêt de quelques minutes, vu par un seul relevé', () => {
    const aller = releve('8:20', '8:20', 112, TRAVAIL, '8:17')
    expect(resume([depart, aller, releve('8:30', '9:00', 120, MARCHE, '8:29')])).toEqual([
      [MAISON, TRAVAIL, '08:00', '08:17', 12],
      [TRAVAIL, MARCHE, '08:20', '08:29', 8],
    ])
    const retour = detecterTrajets([depart, aller, releve('8:40', '9:00', 125, MAISON, '8:38')])
    expect(retour).toMatchObject([{ distanceKm: 12, provisoire: false }, { distanceKm: 13, arrivee: MAISON, allerRetour: false }])
  })

  it('ne coupe pas un trajet quand un relevé est pris en route', () => {
    expect(resume([depart, releve('8:10', '8:10', 104, EN_ROUTE, '8:09'), releve('8:20', '12:00', 112, TRAVAIL, '8:17')]))
      .toEqual([[MAISON, TRAVAIL, '08:00', '08:17', 12]])
  })

  it.each([
    ['le compteur a encore augmenté', releve('8:21', '8:21', 119, TRAVAIL, '8:17'), releve('8:30', '9:30', 120, MARCHE, '8:29')],
    ['le compteur du second arrive en retard', releve('8:30', '8:30', 112, MARCHE, '8:29'), releve('8:35', '9:30', 120, MARCHE, '8:29')],
  ])('garde un seul trajet pour un arrêt court si %s : on ne sait pas répartir les kilomètres', (_quoi, ...suite) => {
    expect(resume([depart, releve('8:20', '8:20', 112, TRAVAIL, '8:17'), ...suite])).toEqual([[MAISON, MARCHE, '08:00', '08:29', 20]])
  })

  it("va jusqu'à la vraie arrivée quand la position arrive après le compteur, ou est corrigée", () => {
    const enRetard = [depart, releve('8:20', '8:20', 120, EN_ROUTE, '8:17'), releve('8:25', '18:00', 120, MARCHE, '8:21')]
    expect(resume(enRetard)).toEqual([[MAISON, MARCHE, '08:00', '08:21', 20]])
    const corrigee: Coordonnees = [4.902, 45.75]
    const precisee = [depart, releve('8:20', '8:20', 112, TRAVAIL, '8:17'), releve('8:25', '8:50', 112, corrigee, '8:19')]
    expect(resume(precisee)).toEqual([[MAISON, corrigee, '08:00', '08:19', 12]])
    expect(reconstituer(precisee).gareeDepuis).toEqual(a('8:19'))
  })

  it('compte le dernier kilomètre reçu un relevé plus tard', () => {
    const releves = [depart, releve('8:20', '8:20', 111, TRAVAIL, '8:14'), releve('8:25', '18:00', 112, TRAVAIL, '8:14')]
    expect(resume(releves)).toEqual([[MAISON, TRAVAIL, '08:00', '08:14', 12]])
    expect(reconstituer(releves).gareeDepuis).toEqual(a('8:14'))
  })

  it('sans date GPS, ne coupe un trajet que pour un arrêt de 10 minutes', () => {
    const pause = (jusqua: string) => detecterTrajets([depart, releve('8:10', jusqua, 104, EN_ROUTE), releve('8:25', '12:00', 112, TRAVAIL)])
    expect(pause('8:19')).toMatchObject([{ distanceKm: 12, arrivee: TRAVAIL }])
    expect(pause('8:20')).toMatchObject([{ distanceKm: 4 }, { distanceKm: 8 }])
  })

  it('attend la seconde donnée quand compteur et position arrivent séparément', () => {
    const attendu = [[MAISON, TRAVAIL, '08:00', '08:17', 12]]
    expect(resume([depart, releve('8:20', '8:20', 112, MAISON, '5:50'), releve('8:30', '9:00', 112, TRAVAIL, '8:17')])).toEqual(attendu)
    expect(resume([depart, releve('8:20', '8:20', 100, TRAVAIL, '8:17'), releve('8:30', '9:00', 112, TRAVAIL, '8:17')])).toEqual(attendu)
  })

  it('retrouve le trajet après des relevés sans position', () => {
    expect(resume([depart, releve('8:20', '8:20', 112, null), releve('8:30', '9:00', 112, TRAVAIL, '8:17')]))
      .toEqual([[MAISON, TRAVAIL, '08:00', '08:17', 12]])
    const longtemps = [depart, releve('8:20', '12:00', 112, null), releve('12:10', '13:00', 112, TRAVAIL, '8:17')]
    expect(detecterTrajets(longtemps)).toMatchObject([{ distanceKm: 12, fin: a('8:17'), departApproximatif: true, coupure: true }])
  })

  it('retrouve le trajet après des relevés sans kilométrage', () => {
    expect(resume([depart, releve('8:20', '12:00', null, TRAVAIL, '8:17'), releve('12:10', '13:00', 112, TRAVAIL, '8:17')]))
      .toMatchObject([[MAISON, TRAVAIL, expect.any(String), '08:17', 12]])
  })

  it('se passe de la date GPS quand elle manque', () => {
    expect(resume([depart, releve('8:20', '12:00', 112, TRAVAIL)])).toEqual([[MAISON, TRAVAIL, '08:00', '08:20', 12]])
  })

  it("ignore l'imprécision du GPS à l'arrêt", () => {
    const aCote: Coordonnees = [4.8005, 45.7003]
    expect(detecterTrajets([depart, releve('8:10', '9:00', 100, aCote, '8:05'), releve('9:10', '9:50', 100, MAISON, '9:05')])).toEqual([])
  })

  it("compte un aller-retour comme un trajet, sans reporter ses kilomètres sur le suivant", () => {
    const releves = [depart, releve('8:20', '12:00', 110, MAISON, '8:15'), releve('12:20', '13:00', 122, TRAVAIL, '12:17')]
    expect(resume(releves)).toEqual([[MAISON, MAISON, '08:00', '08:15', 10], [MAISON, TRAVAIL, '12:00', '12:17', 12]])
    expect(detecterTrajets(releves).map((t) => t.allerRetour)).toEqual([true, false])
  })

  it('reconnaît un aller-retour relevé en route, ou fait pendant une coupure de la collecte', () => {
    expect(detecterTrajets([depart, releve('8:10', '8:10', 104, EN_ROUTE), releve('8:20', '9:00', 110, MAISON, '8:18')]))
      .toMatchObject([{ allerRetour: true, distanceKm: 10, departApproximatif: false }])
    expect(detecterTrajets([depart, releve('18:00', '19:00', 125, MAISON, '17:30')]))
      .toMatchObject([{ allerRetour: true, distanceKm: 25, debut: departPour('17:30', 25), fin: a('17:30'), departApproximatif: true, coupure: true }])
  })

  it("reconnaît un aller-retour quand la position est transmise avant le compteur", () => {
    expect(detecterTrajets([depart, releve('8:20', '8:20', 100, MAISON, '8:15'), releve('8:30', '12:00', 110, MAISON, '8:15'), releve('12:20', '13:00', 122, TRAVAIL, '12:17')]))
      .toMatchObject([{ allerRetour: true, distanceKm: 10 }, { allerRetour: false, distanceKm: 12 }])
  })

  it("date cet aller-retour par la position, pas par l'arrivée tardive du compteur", () => {
    expect(detecterTrajets([depart, releve('8:20', '8:20', 100, MAISON, '8:15'), releve('8:30', '12:00', 110, MAISON, '8:15')]))
      .toMatchObject([{ debut: a('7:55'), fin: a('8:15'), departApproximatif: true, coupure: false }])
  })

  it("ne fait pas partir un trajet le matin quand le dernier kilomètre du précédent est arrivé en retard", () => {
    expect(resume([depart, releve('8:20', '8:30', 111, TRAVAIL, '8:12'), releve('8:40', '18:00', 112, TRAVAIL, '8:12'), releve('18:20', '19:00', 122, MAISON, '18:17')]))
      .toEqual([[MAISON, TRAVAIL, '08:00', '08:12', 11], [TRAVAIL, MAISON, '17:56', '18:17', 11]])
  })

  it("ne prend pas une position sans date pour une position relue, si la voiture les date d'habitude", () => {
    expect(detecterTrajets([depart, releve('8:20', '8:20', 112, MAISON), releve('8:30', '9:30', 112, MAISON, '5:50')])).toEqual([])
  })

  it("n'annonce pas d'aller-retour tant que Renault donne l'ancienne position", () => {
    expect(detecterTrajets([depart, releve('8:20', '9:30', 112, MAISON, '5:50')])).toEqual([])
    expect(detecterTrajets([depart, releve('8:20', '8:20', 112, MAISON, '8:15')])).toMatchObject([{ allerRetour: true, provisoire: true }])
  })

  it('part du nouvel endroit après une manœuvre trop courte pour le compteur', () => {
    expect(resume([depart, releve('8:10', '12:00', 100, VOISIN, '8:05'), releve('12:20', '13:00', 110, TRAVAIL, '12:17')]))
      .toEqual([[VOISIN, TRAVAIL, '12:00', '12:17', 10]])
  })

  it("enregistre un seul trajet aux heures incertaines après une coupure de la collecte", () => {
    expect(detecterTrajets([depart, releve('18:00', '19:00', 125, TRAVAIL, '12:30')])).toMatchObject([
      { distanceKm: 25, debut: departPour('12:30', 25), fin: a('12:30'), departApproximatif: true, coupure: true, provisoire: false },
    ])
  })

  it("sépare le trajet d'avant la coupure de celui d'après", () => {
    expect(resume([depart, releve('8:20', '8:20', 112, TRAVAIL, '8:17'), releve('32:00', '33:00', 137, MARCHE, '31:30')])).toEqual([
      [MAISON, TRAVAIL, '08:00', '08:17', 12],
      [TRAVAIL, MARCHE, '06:56', '07:30', 25],
    ])
  })

  it("déduit l'heure de départ de la distance quand Renault donnait encore l'ancienne position en route", () => {
    expect(detecterTrajets([depart, releve('8:10', '9:00', 150, TRAVAIL, '8:05')])).toMatchObject([
      { debut: departPour('8:05', 50), fin: a('8:05'), departApproximatif: true, coupure: false },
    ])
  })

  it("garde provisoire le dernier trajet tant que la voiture n'a pas été vue à l'arrêt", () => {
    const enRoute = [depart, releve('8:10', '8:10', 104, EN_ROUTE)]
    expect(detecterTrajets(enRoute)).toMatchObject([{ distanceKm: 4, provisoire: true }])
    // Même identifiant, pour que le trajet reste choisi à l'écran quand il s'allonge
    const plusLoin = releve('8:20', '8:20', 160, TRAVAIL)
    expect(detecterTrajets([...enRoute, plusLoin])[0].id).toBe(detecterTrajets(enRoute)[0].id)
    expect(detecterTrajets([...enRoute, releve('8:20', '8:30', 112, TRAVAIL, '8:17')])).toMatchObject([{ distanceKm: 12, provisoire: false }])
  })

  it('attend un compteur très en retard au lieu de perdre le trajet', () => {
    const retard = [depart, releve('8:20', '9:10', 100, TRAVAIL, '8:17'), releve('9:20', '17:00', 112, TRAVAIL, '8:17')]
    expect(detecterTrajets(retard)).toMatchObject([{ distanceKm: 12, debut: a('8:00'), fin: a('8:17'), coupure: false, provisoire: false }])
    expect(resume([...retard, releve('17:20', '20:00', 124, MAISON, '17:17')]).at(-1)).toEqual([TRAVAIL, MAISON, '17:00', '17:17', 12])
  })

  it("prévient qu'il y a peut-être eu plusieurs trajets si le compteur n'arrive qu'au trajet suivant", () => {
    expect(detecterTrajets([depart, releve('8:20', '17:00', 100, TRAVAIL, '8:17'), releve('17:20', '20:00', 112, MARCHE, '17:17')]))
      .toMatchObject([{ depart: MAISON, arrivee: MARCHE, distanceKm: 12, coupure: true }])
  })

  it.each([
    ['tout', 100, MAISON, '5:50'], ['le compteur', 100, TRAVAIL, '8:17'], ['la position', 112, MAISON, '5:50'],
  ])("ignore une ancienne réponse de Renault : %s", (_quoi, km, lieu, gps) => {
    const releves = [depart, releve('8:20', '9:00', 112, TRAVAIL, '8:17'), releve('9:10', '9:10', km, lieu, gps), releve('9:20', '12:00', 112, TRAVAIL, '8:17')]
    expect(resume(releves)).toEqual([[MAISON, TRAVAIL, '08:00', '08:17', 12]])
    expect(reconstituer(releves).gareeDepuis).toEqual(a('8:17'))
  })

  it('continue après une date GPS située dans le futur', () => {
    expect(resume([depart, releve('8:20', '9:00', 112, TRAVAIL, '900:00'), releve('9:20', '10:00', 120, MARCHE, '9:17')]))
      .toEqual([[MAISON, TRAVAIL, '08:00', '08:20', 12], [TRAVAIL, MARCHE, '09:00', '09:17', 8]])
  })

  it('repart de la nouvelle valeur si le compteur recule, et ignore un compteur à zéro', () => {
    expect(resume([depart, releve('8:10', '8:20', 0, MAISON, '5:50'), releve('8:30', '9:00', 112, TRAVAIL, '8:27')]))
      .toEqual([[MAISON, TRAVAIL, '08:20', '08:27', 12]])
    expect(resume([depart, releve('8:10', '9:00', 50, MAISON, '5:50'), releve('9:20', '10:00', 60, TRAVAIL, '9:17')]))
      .toEqual([[MAISON, TRAVAIL, '09:00', '09:17', 10]])
  })

  it('ne trouve rien sans relevé ou sans aucune position', () => {
    expect(detecterTrajets([])).toEqual([])
    expect(detecterTrajets([releve('6:00', '8:00', 100, null), releve('8:20', '9:00', 112, null)])).toEqual([])
  })

  it('donne exactement les mêmes trajets quand on relance le calcul', () => {
    const releves = [depart, releve('8:10', '8:10', 104, EN_ROUTE, '8:09'), releve('8:20', '12:00', 112, TRAVAIL, '8:17')]
    expect(detecterTrajets(releves)).toEqual(detecterTrajets(structuredClone(releves)))
  })
})

describe('gareeDepuis', () => {
  const garee = (...releves: Releve[]) => reconstituer(releves).gareeDepuis
  const arrivee = releve('8:20', '12:00', 112, TRAVAIL, '8:17')

  it("donne l'heure d'arrivée du dernier trajet, ou de la dernière manœuvre", () => {
    expect(garee(depart, arrivee)).toEqual(a('8:17'))
    expect(garee(depart, releve('18:00', '19:00', 125, TRAVAIL, '12:30'))).toEqual(a('12:30'))
    expect(garee(depart, releve('8:20', '9:00', 100, VOISIN, '8:17'))).toEqual(a('8:17'))
  })

  it("ne dit rien si la voiture roule peut-être", () => {
    expect(garee(depart, releve('8:10', '8:10', 104, EN_ROUTE, '8:09'))).toBeNull()
    // Le compteur a augmenté, mais Renault donne encore l'ancienne position
    expect(garee(depart, arrivee, releve('12:10', '12:10', 115, TRAVAIL, '8:17'))).toBeNull()
  })

  it("ne dit rien si l'arrivée n'a pas été vue", () => {
    expect(garee()).toBeNull()
    expect(garee(depart)).toBeNull()
    expect(garee(depart, releve('18:00', '19:00', 125, TRAVAIL))).toBeNull()
  })
})
