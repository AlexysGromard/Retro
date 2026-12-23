import type { ComponentProps } from 'react'
import styles from './Bouton.module.css'

/** Bouton blanc pour l'action principale d'un écran, bordé pour les autres. */
export function Bouton({ discret, ...proprietes }: { discret?: boolean } & Omit<ComponentProps<'button'>, 'className'>) {
  return <button type="button" {...proprietes} className={`${styles.bouton} ${discret ? styles.discret : styles.principal}`} />
}
