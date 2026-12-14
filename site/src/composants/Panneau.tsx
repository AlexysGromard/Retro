import type { ReactNode } from 'react'
import styles from './Panneau.module.css'

/** Bloc de contenu : un titre, à droite une précision ou des boutons, puis le contenu. */
export function Panneau({ titre, precision, actions, children }: {
  titre: string
  precision?: ReactNode
  actions?: ReactNode
  children: ReactNode
}) {
  return (
    <article className={styles.panneau}>
      <div className={styles.entete}>
        <h2 className={styles.titre}>{titre}</h2>
        {precision && <p className={styles.precision}>{precision}</p>}
        {actions}
      </div>
      {children}
    </article>
  )
}
