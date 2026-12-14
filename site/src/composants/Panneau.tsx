import type { ReactNode } from 'react'
import styles from './Panneau.module.css'

/** Carte de contenu : un titre, une précision à droite, puis le contenu. */
export function Panneau({ titre, precision, actions, children, className }: {
  titre: string
  precision?: ReactNode
  actions?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <article className={`${styles.panneau} ${className ?? ''}`}>
      <div className={styles.entete}>
        <h2 className={styles.titre}>{titre}</h2>
        {precision && <p className={styles.precision}>{precision}</p>}
        {actions}
      </div>
      {children}
    </article>
  )
}
