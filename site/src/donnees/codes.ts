// Codes de récupération (EF-48) : créés ici, jamais envoyés en entier au serveur.

/** Sans I, L, O ni U, qui se confondent à la lecture */
const ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ'
/** 25 signes de 5 bits : 125 bits au hasard, impossibles à deviner même avec une copie de la base */
const LONGUEUR = 25
const NOMBRE = 10
/** À ne jamais changer : les codes déjà imprimés ne marcheraient plus */
const USAGE = 'retro recuperation preuve v1'

/** Un octet sur 256 donne chaque signe avec la même chance, car 256 est un multiple de 32 */
const nouveauCode = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(LONGUEUR)), (octet) => ALPHABET[octet % ALPHABET.length]).join('')

export const nouveauxCodes = () => Array.from({ length: NOMBRE }, nouveauCode)

export const CODE_INCOMPLET = 'Ce code n\'est pas complet : il compte 25 lettres et chiffres.'

/** « ABCDE-FGHJK-… », plus facile à recopier */
export const presenter = (code: string) => code.match(/.{5}/g)!.join('-')

/** Code tel qu'il a été créé, d'après ce que l'utilisateur a tapé ; undefined s'il ne peut pas être bon. */
export function lireCode(saisie: string): string | undefined {
  const code = saisie.toUpperCase().replaceAll('O', '0').replace(/[IL]/g, '1').replace(/[\s-]/g, '')
  return code.length === LONGUEUR && [...code].every((signe) => ALPHABET.includes(signe)) ? code : undefined
}

/**
 * Valeur tirée du code, qui suffit au serveur pour le reconnaître.
 * On ne peut pas remonter au code, qui ouvre aussi la clé des positions, avec un autre usage (cle.ts).
 */
export async function prouver(code: string): Promise<string> {
  const texte = new TextEncoder()
  const cle = await crypto.subtle.importKey('raw', texte.encode(code), 'HKDF', false, ['deriveBits'])
  const bits = await crypto.subtle.deriveBits(
    { name: 'HKDF', hash: 'SHA-256', salt: new Uint8Array(), info: texte.encode(USAGE) }, cle, 256)
  return btoa(String.fromCharCode(...new Uint8Array(bits))).replaceAll('+', '-').replaceAll('/', '_').replace('=', '')
}
