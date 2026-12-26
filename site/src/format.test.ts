import { describe, expect, it } from 'vitest'
import { distance, duree, dureeApproximative, heureApproximative, ilYa, jourRelatif, momentRelatif } from './format'

const maintenant = new Date(2026, 11, 14, 18, 30)

describe('ilYa', () => {
  it.each([
    [new Date(2026, 11, 14, 18, 30, 20), "à l'instant"],
    [new Date(2026, 11, 14, 18, 26), 'il y a 4 min'],
    [new Date(2026, 11, 14, 16, 0), 'il y a 2 h'],
    [new Date(2026, 11, 11, 18, 0), 'il y a 3 j'],
  ])('%s → %s', (d, attendu) => expect(ilYa(d, maintenant)).toBe(attendu))
})

describe('jourRelatif', () => {
  it("nomme aujourd'hui et hier", () => {
    expect(jourRelatif(new Date(2026, 11, 14, 0, 5), maintenant)).toBe("Aujourd'hui")
    expect(jourRelatif(new Date(2026, 11, 13, 23, 59), maintenant)).toBe('Hier')
  })
})

describe('momentRelatif', () => {
  it("ne précise le jour que s'il n'est pas aujourd'hui", () => {
    expect(momentRelatif(new Date(2026, 11, 14, 8, 5), maintenant)).toBe('08:05')
    expect(momentRelatif(new Date(2026, 11, 13, 20, 25), maintenant)).toBe('hier à 20:25')
    expect(momentRelatif(new Date(2026, 11, 7, 20, 25), maintenant)).toBe('lun. 7 déc. à 20:25')
  })
})

describe('dureeApproximative', () => {
  it.each([[0, 'environ 1 min'], [7, 'environ 7 min'], [13, 'environ 15 min'], [58, 'environ 1 h 00'], [147, 'environ 2 h 25']])('%i min', (minutes, attendu) => {
    expect(dureeApproximative(new Date(0), new Date(minutes * 60_000))).toBe(attendu)
  })
})

describe('heureApproximative', () => {
  it('arrondit à 5 minutes en dessous', () => {
    expect(heureApproximative(new Date(2026, 11, 14, 8, 9, 59))).toBe('vers 08:05')
    expect(heureApproximative(new Date(2026, 11, 14, 8, 0))).toBe('vers 08:00')
  })
})

describe('distance', () => {
  it('garde au plus une décimale, à la française', () => {
    expect(distance(12)).toBe('12 km')
    expect(distance(12.5)).toBe('12,5 km')
    expect(distance(0)).toBe('moins de 100 m')
  })
})

describe('duree', () => {
  it('écrit les minutes puis les heures', () => {
    expect(duree(new Date(2026, 11, 14, 17, 58), new Date(2026, 11, 14, 18, 24))).toBe('26 min')
    expect(duree(new Date(2026, 11, 14, 8, 0), new Date(2026, 11, 14, 9, 5))).toBe('1 h 05')
  })
})
