import { expect, it } from 'vitest'
import { creerPdf } from './pdf'

it('écrit un PDF dont la table donne la bonne position de chaque objet', () => {
  const pdf = String.fromCharCode(...creerPdf('Clés (é)', [{ texte: 'Accès \\ (à garder)' }, { texte: 'ABCDE', police: 'fixe' }]))
  expect(pdf).toMatch(/^%PDF-1\.4\n[^]*%%EOF\n$/)
  expect(pdf).toContain('(Accès \\\\ \\(à garder\\)) Tj')
  const table = Number(/startxref\n(\d+)/.exec(pdf)![1])
  const positions = [...pdf.slice(table).matchAll(/^(\d{10}) 00000 n $/gm)].map((ligne) => Number(ligne[1]))
  expect(positions).toHaveLength(5)
  positions.forEach((position, i) => expect(pdf.slice(position)).toMatch(new RegExp(`^${i + 1} 0 obj\n`)))
  const [, longueur, dessin] = /\/Length (\d+) >>\nstream\n([^]*)\nendstream/.exec(pdf)!
  expect(dessin).toHaveLength(Number(longueur))
})
