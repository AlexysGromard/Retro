import { describe, expect, it } from 'vitest'
import { lireCode, nouveauxCodes, presenter, prouver } from './codes'

describe('nouveauxCodes', () => {
  it('crée dix codes différents, relus tels quels', () => {
    const codes = nouveauxCodes()
    expect(new Set(codes).size).toBe(10)
    for (const code of codes) {
      expect(presenter(code)).toMatch(/^([0-9A-HJKMNP-TV-Z]{5}-){4}[0-9A-HJKMNP-TV-Z]{5}$/)
      expect(lireCode(presenter(code))).toBe(code)
    }
  })
})

describe('lireCode', () => {
  it('accepte les minuscules, les espaces et les lettres confondues avec un chiffre', () => {
    expect(lireCode(' oi234 56789-abcde fghjk\nmnpqr ')).toBe('0123456789ABCDEFGHJKMNPQR')
  })

  it.each(['', '0123456789ABCDEFGHJKMNPQ', '0123456789ABCDEFGHJKMNPQRS', '0123456789ABCDEFGHJKMNPQU'])('refuse « %s »', (saisie) => {
    expect(lireCode(saisie)).toBeUndefined()
  })
})

describe('prouver', () => {
  it('donne toujours la même valeur, calculée ici par un autre programme', async () => {
    // cryptography (Python) : HKDF(SHA256(), 32, None, b"retro recuperation preuve v1").derive(b"0123…PQR")
    expect(await prouver('0123456789ABCDEFGHJKMNPQR')).toBe('EZr95AYwxIwsXg52t53apdJR5upOV-Oz3Wv0gBD6V5c')
  })
})
