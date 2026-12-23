// Écrit un PDF d'une page sans bibliothèque : aucun code extérieur ne voit les codes de récupération.

export interface Ligne {
  texte: string
  police?: 'normale' | 'grasse' | 'fixe'
  taille?: number
  /** Distance avec la ligne du dessus, en points */
  ecart?: number
}

const POLICES = { normale: 'Helvetica', grasse: 'Helvetica-Bold', fixe: 'Courier-Bold' }
const [LARGEUR, HAUTEUR, MARGE] = [595, 842, 64] // A4, en points

/** Texte entre parenthèses, tel que le format PDF l'écrit. Lettres françaises comprises, mais pas « ’ » ni « … ». */
const chaine = (texte: string) => `(${texte.replace(/[\\()]/g, '\\$&')})`

export function creerPdf(titre: string, lignes: Ligne[]): Uint8Array<ArrayBuffer> {
  let y = HAUTEUR - MARGE
  const dessin = lignes.map(({ texte, police = 'normale', taille = 11, ecart = 18 }) => {
    y -= ecart
    return `BT /${police} ${taille} Tf ${MARGE} ${y} Td ${chaine(texte)} Tj ET`
  }).join('\n')
  const polices = Object.entries(POLICES).map(([nom, base]) =>
    `/${nom} << /Type /Font /Subtype /Type1 /BaseFont /${base} /Encoding /WinAnsiEncoding >>`).join(' ')
  const objets = [
    '<< /Type /Catalog /Pages 2 0 R /Lang (fr-FR) >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${LARGEUR} ${HAUTEUR}] /Contents 4 0 R /Resources << /Font << ${polices} >> >> >>`,
    `<< /Length ${dessin.length} >>\nstream\n${dessin}\nendstream`,
    `<< /Title ${chaine(titre)} >>`,
  ]
  let pdf = '%PDF-1.4\n'
  const positions = objets.map((objet, i) => {
    const position = pdf.length
    pdf += `${i + 1} 0 obj\n${objet}\nendobj\n`
    return position
  })
  const table = pdf.length
  pdf += `xref\n0 ${objets.length + 1}\n0000000000 65535 f \n`
  pdf += positions.map((p) => `${String(p).padStart(10, '0')} 00000 n \n`).join('')
  pdf += `trailer\n<< /Size ${objets.length + 1} /Root 1 0 R /Info 5 0 R >>\nstartxref\n${table}\n%%EOF\n`
  // Un octet par caractère, comme les longueurs et les positions ci-dessus
  return Uint8Array.from(pdf, (caractere) => caractere.charCodeAt(0))
}
