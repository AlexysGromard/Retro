import type { ReactNode } from 'react'
import styles from './Message.module.css'

/** Explique pourquoi il n'y a rien à afficher et ce qu'il faut faire. */
export function Message({ titre, niveau: Titre = 'h1', onReessayer, lien, children }: {
  titre: string
  /** « h2 » si la page a déjà un titre principal */
  niveau?: 'h1' | 'h2'
  onReessayer?: () => void
  /** Page où agir */
  lien?: { href: string; texte: string }
  children: ReactNode
}) {
  return (
    <section role="status" className={styles.message}>
      <Titre className={styles.titre}>{titre}</Titre>
      <p className={styles.texte}>{children}</p>
      {lien && <a className={styles.bouton} href={lien.href}>{lien.texte}</a>}
      {onReessayer && <button type="button" className={styles.bouton} onClick={onReessayer}>Réessayer</button>}
    </section>
  )
}
