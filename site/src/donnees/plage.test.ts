import { describe, expect, it } from 'vitest'
import { ancreDe, decaler, dePlage, lirePlage, plageDe } from './plage'

const jour = (a: number, m: number, j: number) => new Date(a, m - 1, j)

describe('plageDe', () => {
  it('prend le jour, la semaine du lundi au dimanche ou le mois entier', () => {
    const jeudi = new Date(2026, 11, 24, 15, 30)
    expect(plageDe('jour', jeudi)).toEqual({ genre: 'jour', debut: jour(2026, 12, 24), fin: jour(2026, 12, 24) })
    expect(plageDe('semaine', jeudi)).toEqual({ genre: 'semaine', debut: jour(2026, 12, 21), fin: jour(2026, 12, 27) })
    expect(plageDe('mois', jeudi)).toEqual({ genre: 'mois', debut: jour(2026, 12, 1), fin: jour(2026, 12, 31) })
  })
})

describe('decaler', () => {
  it("passe d'une période à l'autre, même au changement d'heure et d'année", () => {
    expect(decaler(plageDe('jour', jour(2026, 10, 26)), -1).debut).toEqual(jour(2026, 10, 25))
    expect(decaler(plageDe('semaine', jour(2026, 10, 19)), 1)).toMatchObject({ debut: jour(2026, 10, 26), fin: jour(2026, 11, 1) })
    expect(decaler(plageDe('mois', jour(2027, 1, 31)), -1)).toMatchObject({ debut: jour(2026, 12, 1), fin: jour(2026, 12, 31) })
    expect(decaler(plageDe('mois', jour(2027, 1, 31)), 1)).toMatchObject({ debut: jour(2027, 2, 1), fin: jour(2027, 2, 28) })
  })
})

describe("la période dans l'adresse", () => {
  it('se relit telle quelle', () => {
    for (const plage of [...(['jour', 'semaine', 'mois'] as const).map((g) => plageDe(g, jour(2026, 3, 29))),
      { genre: 'dates' as const, debut: jour(2025, 12, 30), fin: jour(2026, 1, 2) }]) {
      expect(lirePlage(ancreDe(plage))).toEqual(plage)
    }
    expect(ancreDe(plageDe('semaine', jour(2026, 12, 24)))).toBe('#semaine=2026-12-21')
    expect(ancreDe({ genre: 'dates', debut: jour(2026, 12, 1), fin: jour(2026, 12, 9) })).toBe('#dates=2026-12-01,2026-12-09')
  })

  it.each(['', '#', '#compte', '#derniers', '#jour', '#jour=', '#jour=2026-02-31', '#jour=2026-13-01', '#jour=0026-01-01', '#annee=2026-01-01',
    '#jour=2026-01-01,2026-01-02', '#dates=2026-01-01', '#dates=2026-01-02,2026-01-01', '#dates=2026-01-01,2026-01-02,2026-01-03', '#semaine=<script>'])(
    'ignore %s', (ancre) => expect(lirePlage(ancre)).toBeNull())
})

it("range un trajet au jour de son arrivée, dernier jour compris", () => {
  const plage = plageDe('jour', jour(2026, 12, 24))
  const arrivees = [new Date(2026, 11, 23, 23, 59), jour(2026, 12, 24), new Date(2026, 11, 24, 23, 59, 59), jour(2026, 12, 25)]
  expect(arrivees.map((fin) => dePlage({ fin }, plage))).toEqual([false, true, true, false])
})
