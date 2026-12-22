import type { ReactNode } from 'react'
import styles from './Message.module.css'

/** Explique pourquoi il n'y a rien à afficher et ce qu'il faut faire. */
export function Message({ titre, onReessayer, children }: { titre: string; onReessayer: () => void; children: ReactNode }) {
  return (
    <section role="status" className={styles.message}>
      <h1 className={styles.titre}>{titre}</h1>
      <p className={styles.texte}>{children}</p>
      <button type="button" className={styles.bouton} onClick={onReessayer}>Réessayer</button>
    </section>
  )
}
