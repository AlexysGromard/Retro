import { describe, expect, it } from 'vitest'
import { surPeriode } from './kilometrage'

const jour = (j: number) => new Date(2026, 11, j)

describe('surPeriode', () => {
  const points = Array.from({ length: 10 }, (_, i) => ({ jour: jour(i + 1), kilometrage: 1000 + i * 30 }))

  it('compte la distance depuis la veille de la période', () => {
    const resume = surPeriode(points, 'semaine')
    expect(resume.points).toHaveLength(8)
    expect(resume.parcourus).toBe(210)
    expect(resume.moyenneParJour).toBe(30)
    expect(resume.projectionAnnuelle).toBe(11000)
  })

  it('part du dernier relevé avant la période quand des jours manquent', () => {
    const avecTrou = points.filter((p) => p.jour.getDate() !== 3)
    const resume = surPeriode(avecTrou, 'semaine')
    expect(resume.points[0].jour).toEqual(jour(2))
    expect(resume.parcourus).toBe(240)
    expect(resume.moyenneParJour).toBe(30)
  })

  it('se contente des points disponibles', () => {
    const resume = surPeriode(points, 'annee')
    expect(resume.points).toHaveLength(10)
    expect(resume.parcourus).toBe(270)
    expect(resume.moyenneParJour).toBe(30)
  })

  it('renvoie zéro sans au moins deux points', () => {
    expect(surPeriode(points.slice(0, 1), 'mois')).toMatchObject({ parcourus: 0, moyenneParJour: 0 })
    expect(surPeriode([], 'mois')).toMatchObject({ parcourus: 0, points: [] })
  })
})
