import { describe, expect, it } from 'vitest'
import { duree, ilYa, jourRelatif, momentRelatif } from './format'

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

describe('duree', () => {
  it('écrit les minutes puis les heures', () => {
    expect(duree(new Date(2026, 11, 14, 17, 58), new Date(2026, 11, 14, 18, 24))).toBe('26 min')
    expect(duree(new Date(2026, 11, 14, 8, 0), new Date(2026, 11, 14, 9, 5))).toBe('1 h 05')
  })
})
