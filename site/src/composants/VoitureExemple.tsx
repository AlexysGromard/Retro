import type { Commande } from '../donnees/types'
import { Silhouette } from './Silhouette'

// Une photo de Renault ne peut pas être publiée avec le code : elle reste dans site/prive, ignoré par Git (docs/guide.md).
// Lue à la construction du site : sans ce fichier, rien n'est demandé au serveur.
const photo: string | undefined = Object.values(
  import.meta.glob<string>('../../prive/voiture.webp', { eager: true, query: '?url', import: 'default' }),
)[0]

/** La voiture des pages ouvertes à tous. Ce n'est jamais celle d'un utilisateur. */
export function VoitureExemple(props: { effet: Commande | null; className?: string }) {
  return <Silhouette {...props} photo={photo} />
}
