import { describe, expect, it } from 'vitest'
import { parJour, surPeriode } from './kilometrage'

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

  it('renvoie une liste vide sans relevé', () => expect(parJour([])).toEqual([]))
})
