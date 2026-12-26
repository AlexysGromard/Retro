import { describe, expect, it } from 'vitest'
import { avantSuivi, distances, graduations, moyenne, parJour, surPeriode, type Pas } from './kilometrage'

const jour = (j: number) => new Date(2026, 11, j)

describe('surPeriode', () => {
  const points = Array.from({ length: 10 }, (_, i) => ({ jour: jour(i + 1), kilometrage: 1000 + i * 30 }))

  it('compte la distance depuis la veille de la période', () => {
    const resume = surPeriode(points, 'semaine')
    expect(resume.points).toHaveLength(8)
    expect(resume.parcourus).toBe(210)
    expect(resume.moyenneParJour).toBe(30)
    expect(resume.projectionAnnuelle).toBe(11000)
    expect(resume.depuis).toBeNull()
  })

  it('part du dernier relevé avant la période quand des jours manquent', () => {
    const avecTrou = points.filter((p) => p.jour.getDate() !== 3)
    const resume = surPeriode(avecTrou, 'semaine')
    expect(resume.points[0].jour).toEqual(jour(2))
    expect(resume.parcourus).toBe(240)
    expect(resume.moyenneParJour).toBe(30)
  })

  it("annonce la vraie date de départ après une longue coupure de la collecte", () => {
    const coupure = [{ jour: jour(1), kilometrage: 80 }, { jour: jour(2), kilometrage: 100 }, { jour: jour(22), kilometrage: 900 }]
    expect(surPeriode(coupure, 'semaine')).toMatchObject({ parcourus: 800, moyenneParJour: 40, depuis: jour(2) })
    // Le point placé la veille du premier relevé n'est pas une vraie date de relevé
    const debut = [{ jour: jour(1), kilometrage: 100, premierReleve: true }, { jour: jour(22), kilometrage: 900 }]
    expect(surPeriode(debut, 'semaine').depuis).toEqual(jour(2))
  })

  it('se contente des points disponibles', () => {
    const resume = surPeriode(points, 'annee')
    expect(resume.points).toHaveLength(10)
    expect(resume.parcourus).toBe(270)
    expect(resume.moyenneParJour).toBe(30)
    expect(resume.depuis).toEqual(jour(1))
  })

  it("n'extrapole pas sur un an avec moins de 7 jours", () => {
    expect(surPeriode(points.slice(0, 7), 'annee').projectionAnnuelle).toBeNull()
    expect(surPeriode(points.slice(0, 8), 'annee').projectionAnnuelle).toBe(11000)
  })

  it('renvoie zéro sans au moins deux points', () => {
    expect(surPeriode(points.slice(0, 1), 'mois')).toMatchObject({ parcourus: 0, moyenneParJour: 0 })
    expect(surPeriode([], 'mois')).toMatchObject({ parcourus: 0, points: [] })
  })
})

describe('parJour', () => {
  const palier = (kilometrage: number, depuis: Date, jusqua = depuis) => ({ kilometrage, depuis, jusqua })
  const a = (j: number, h: number) => new Date(2026, 11, j, h)
  const resultat = (...paliers: ReturnType<typeof palier>[]) =>
    parJour(paliers).map((p) => [p.jour.getDate(), p.kilometrage])

  it('compte la distance du premier jour, depuis le premier relevé', () => {
    const points = parJour([palier(100, a(3, 8)), palier(112, a(3, 18))])
    expect(points).toEqual([
      { jour: jour(2), kilometrage: 100, premierReleve: true },
      { jour: jour(3), kilometrage: 112 },
    ])
    expect(surPeriode(points, 'semaine')).toMatchObject({ parcourus: 12, moyenneParJour: 12, depuis: jour(3) })
  })

  it('garde un point pour chaque jour sans trajet', () => {
    expect(resultat(palier(100, a(3, 8), a(6, 9)), palier(120, a(6, 20)))).toEqual([[2, 100], [3, 100], [4, 100], [5, 100], [6, 120]])
  })

  it("n'invente pas de point pour les jours sans relevé", () => {
    expect(resultat(palier(100, a(3, 8)), palier(180, a(7, 8)))).toEqual([[2, 100], [3, 100], [7, 180]])
  })

  it('reste trié si le véhicule renvoie une valeur aberrante', () => {
    expect(resultat(palier(100, a(3, 8), a(6, 8)), palier(0, a(4, 8)))).toEqual([[2, 100], [3, 100], [4, 100], [5, 100], [6, 100]])
  })

  it("ne saute aucun jour au changement d'heure", () => {
    const points = parJour([palier(100, new Date(2026, 9, 24, 8), new Date(2026, 9, 26, 8))])
    expect(points.map((p) => p.jour.getDate())).toEqual([23, 24, 25, 26])
  })

  it('ignore un compteur à zéro, que Renault envoie quand la valeur manque', () => {
    expect(resultat(palier(0, a(2, 8)), palier(100, a(3, 8)), palier(0, a(4, 8)), palier(112, a(5, 8)))).toEqual([[2, 100], [3, 100], [5, 112]])
    expect(parJour([palier(0, a(3, 8))])).toEqual([])
  })

  it('ignore une valeur fausse de passage, trop haute ou trop basse', () => {
    const autour = [palier(100, a(3, 8), a(3, 20)), palier(112, a(5, 8), a(5, 20))]
    for (const fausse of [5000, 7]) {
      expect(resultat(autour[0], palier(fausse, a(4, 8)), autour[1])).toEqual([[2, 100], [3, 100], [5, 112]])
    }
    // Une valeur juste, vue juste avant une valeur fausse
    expect(resultat(palier(100, a(3, 8)), palier(112, a(4, 8)), palier(7, a(4, 9)), palier(120, a(5, 8)))).toEqual([[2, 100], [3, 100], [4, 112], [5, 120]])
    // Une valeur fausse qui a duré n'en rend pas une autre juste
    expect(resultat(autour[0], palier(5000, a(4, 8), a(4, 9)), palier(8000, a(4, 10)), autour[1])).toEqual([[2, 100], [3, 100], [4, 5000], [5, 112]])
    // Pas encore confirmée
    expect(resultat(...autour, palier(7, a(6, 8)))).toEqual([[2, 100], [3, 100], [5, 112]])
  })

  it('renvoie une liste vide sans relevé', () => expect(parJour([])).toEqual([]))
})

describe('distances', () => {
  const date = (mois: number, j: number, h = 12) => new Date(2026, mois - 1, j, h)
  const palier = (kilometrage: number, depuis: Date, jusqua = depuis) => ({ kilometrage, depuis, jusqua })
  const calculer = (pas: Pas, maintenant: Date, ...paliers: ReturnType<typeof palier>[]) => distances(parJour(paliers), pas, maintenant)
  const resume = (barres: ReturnType<typeof distances>) => barres.map((b) => [b.debut.getDate(), b.distance])

  it("compte chaque jour, jusqu'à aujourd'hui", () => {
    const barres = calculer('jour', date(12, 10), palier(100, date(12, 7, 8)), palier(112, date(12, 7, 18), date(12, 9, 8)), palier(120, date(12, 9, 9), date(12, 10)))
    expect(resume(barres)).toEqual([[7, 12], [8, 0], [9, 8], [10, 0]])
    expect(barres.map((b) => b.enCours)).toEqual([false, false, false, true])
    expect(barres.every((b) => !b.depuis && !b.jusqua)).toBe(true)
  })

  it('fait commencer les semaines le lundi et les mois le 1er', () => {
    // Dimanche 6 décembre, puis lundi 7
    const paliers = [palier(100, date(11, 28)), palier(150, date(11, 30), date(12, 5)), palier(160, date(12, 6), date(12, 6, 23)), palier(200, date(12, 7, 0), date(12, 9))]
    expect(resume(calculer('semaine', date(12, 9), ...paliers))).toEqual([[23, 0], [30, 60], [7, 40]])
    expect(calculer('semaine', date(12, 9), ...paliers)[1].fin).toEqual(new Date(2026, 11, 6))
    expect(resume(calculer('mois', date(12, 9), ...paliers))).toEqual([[1, 50], [1, 50]])
  })

  it('signale une période sans relevé au lieu de compter zéro', () => {
    const barres = calculer('jour', date(12, 10), palier(100, date(12, 6, 8)), palier(180, date(12, 9, 8)))
    // Le 9 rassemble aussi les kilomètres du 7 et du 8 ; aujourd'hui n'a pas encore été relevé
    expect(resume(barres)).toEqual([[6, 0], [7, null], [8, null], [9, 80], [10, null]])
    expect(barres.map((b) => b.depuis)).toEqual([null, null, null, date(12, 6, 0), null])
  })

  it('ne signale rien si la voiture n\'a pas roulé pendant la coupure', () => {
    expect(resume(calculer('jour', date(12, 9), palier(100, date(12, 6), date(12, 9))))).toEqual([[6, 0], [7, 0], [8, 0], [9, 0]])
  })

  it('dit quand une coupure touche deux semaines', () => {
    const [avant, apres] = calculer('semaine', date(12, 13), palier(100, date(11, 30)), palier(130, date(12, 4)), palier(200, date(12, 9), date(12, 13)))
    expect(avant).toMatchObject({ distance: 30, depuis: null, jusqua: date(12, 4, 0) })
    expect(apres).toMatchObject({ distance: 70, depuis: date(12, 4, 0), jusqua: null })
  })

  it('signale une coupure dès un seul jour manquant', () => {
    expect(calculer('jour', date(12, 9), palier(100, date(12, 7)), palier(130, date(12, 9))).at(-1)).toMatchObject({ distance: 30, depuis: date(12, 7, 0) })
  })

  it("n'annonce une coupure pour la période en cours qu'après un jour entier sans relevé", () => {
    const jusqua = (dernier: number) => calculer('mois', date(12, 9), palier(100, date(11, 20)), palier(130, date(12, dernier))).at(-1)!.jusqua
    expect(jusqua(9)).toBeNull()
    expect(jusqua(8)).toBeNull()
    expect(jusqua(7)).toEqual(date(12, 7, 0))
  })

  it('dit que la première période est incomplète', () => {
    const barres = calculer('mois', date(12, 9), palier(100, date(11, 12)), palier(150, date(11, 30), date(12, 9)))
    expect(barres.map((b) => b.premierReleve)).toEqual([date(11, 12, 0), null])
    // Même le premier du mois : la voiture a pu rouler avant, dans la journée
    expect(calculer('mois', date(12, 9), palier(100, date(12, 1)))[0].premierReleve).toEqual(date(12, 1, 0))
  })

  it.each<[Pas, number]>([['jour', 14], ['semaine', 12], ['mois', 12]])("la somme des barres est l'écart du compteur (%s)", (pas, maximum) => {
    // Un an et demi de relevés, avec des coupures de 1 à 40 jours et les deux changements d'heure
    let km = 1000, graine = 7
    const hasard = (n: number) => (graine = (graine * 16807) % 2147483647) % n
    const paliers: ReturnType<typeof palier>[] = []
    for (let j = 0; j < 550; j += hasard(12) ? 1 : 1 + hasard(40)) {
      const debut = new Date(2025, 5, 1 + j, hasard(24), hasard(60))
      paliers.push(palier(km += hasard(3) ? 0.25 * (1 + hasard(300)) : 0, debut))
    }
    const uniques = paliers.filter((p, i) => p.kilometrage !== paliers[i - 1]?.kilometrage)
    const points = parJour(uniques), maintenant = new Date(2026, 11, 9, 12)
    const barres = distances(points, pas, maintenant)
    expect(barres).toHaveLength(maximum)
    const depart = points.findLast((p) => p.jour < barres[0].debut)!
    expect(barres.reduce((somme, b) => somme + (b.distance ?? 0), 0)).toBe(points.at(-1)!.kilometrage - depart.kilometrage)
    // Les périodes se suivent sans trou ni recouvrement, même au changement d'heure
    barres.slice(1).forEach((b, i) => {
      const lendemain = new Date(barres[i].fin.getFullYear(), barres[i].fin.getMonth(), barres[i].fin.getDate() + 1)
      expect(b.debut).toEqual(lendemain)
    })
  })

  it('ne compte jamais une distance négative si le compteur recule pour de bon', () => {
    const paliers = [palier(100, date(12, 6)), palier(120, date(12, 7), date(12, 7, 20)), palier(90, date(12, 8), date(12, 8, 20)), palier(95, date(12, 9))]
    expect(resume(calculer('jour', date(12, 9), ...paliers))).toEqual([[6, 0], [7, 20], [8, 0], [9, 5]])
    expect(calculer('semaine', date(12, 9), ...paliers).at(-1)!.distance).toBe(25)
    expect(surPeriode(parJour(paliers), 'mois').parcourus).toBe(25)
  })

  it("compte au bon jour un trajet fait la nuit du changement d'heure", () => {
    const barres = calculer('jour', date(10, 26), palier(100, date(10, 24)), palier(110, new Date(2026, 9, 25, 0, 30)), palier(125, new Date(2026, 9, 25, 23, 30), date(10, 26)))
    expect(resume(barres)).toEqual([[24, 0], [25, 25], [26, 0]])
  })

  it("finit chaque période à minuit, même au changement d'heure", () => {
    expect(calculer('jour', date(10, 26), palier(100, date(10, 25), date(10, 26)))[0].fin).toEqual(date(10, 25, 0))
  })

  it('renvoie une liste vide sans relevé', () => expect(distances([], 'jour', date(12, 9))).toEqual([]))

  it('ne fait la moyenne que des périodes complètes', () => {
    const paliers = [palier(100, date(11, 25)), palier(500, date(11, 29)), palier(560, date(12, 5), date(12, 6)), palier(600, date(12, 12), date(12, 13)), palier(900, date(12, 15))]
    // Première semaine incomplète et semaine en cours écartées : (60 + 40) / 2
    expect(moyenne(calculer('semaine', date(12, 15), ...paliers))).toBe(50)
    expect(moyenne(calculer('semaine', date(12, 9), ...paliers.slice(0, 3)))).toBeNull()
    // Le 7 n'a été relevé qu'à partir de 22 h : il ne reste qu'un jour complet
    expect(moyenne(calculer('jour', date(12, 9), palier(100, date(12, 7, 22)), palier(140, date(12, 8)), palier(150, date(12, 9))))).toBeNull()
    // Une coupure du 5 au 9 fausse les deux semaines qu'elle touche
    const coupure = [palier(100, date(11, 15)), palier(110, date(11, 22)), palier(140, date(11, 29)), palier(150, date(12, 5)), palier(900, date(12, 9), date(12, 13)), palier(920, date(12, 20), date(12, 21))]
    expect(moyenne(calculer('semaine', date(12, 22), ...coupure))).toBe((10 + 30 + 20) / 3)
  })
})

it.each([[0, [0, 1]], [3, [0, 1, 2, 3]], [63, [0, 20, 40, 60, 80]], [191, [0, 50, 100, 150, 200]], [616, [0, 200, 400, 600, 800]], [0.4, [0, 1]]])(
  'gradue de 0 à %d avec des valeurs rondes', (maximum, attendues) => expect(graduations(maximum)).toEqual(attendues))

describe('avantSuivi', () => {
  const mercredi = new Date(2026, 11, 23), maintenant = new Date(2026, 11, 26, 12)
  const barres = (pas: Pas) => distances(
    parJour([{ kilometrage: 1000, depuis: mercredi, jusqua: mercredi }, { kilometrage: 1030, depuis: maintenant, jusqua: maintenant }]), pas, maintenant)

  it.each([['jour', 14], ['semaine', 12], ['mois', 12]] as const)('complète le graphique par %s jusqu\'à %i places', (pas, places) => {
    const avant = avantSuivi(barres(pas), pas), toutes = [...avant, ...barres(pas)]
    expect(toutes).toHaveLength(places)
    // Les périodes se suivent, sans trou ni doublon
    toutes.slice(1).forEach((b, i) => expect(b.debut).toEqual(new Date(toutes[i].fin.getFullYear(), toutes[i].fin.getMonth(), toutes[i].fin.getDate() + 1)))
  })

  it('ne montre rien sans relevé', () => expect(avantSuivi([], 'mois')).toEqual([]))
})
