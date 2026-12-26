import { VoitureExemple } from '../VoitureExemple'
import styles from './Route.module.css'

/** Une voiture part, roule et arrive : la ligne qu'elle laisse est un trajet, comme Rétro le montre. */
export function Route() {
  return (
    <div aria-hidden="true" className={styles.route}>
      <div className={styles.trajet}>
        <span className={styles.ligne} />
        <span className={styles.depart}><i />08:12</span>
        <span className={styles.distance}>12 km</span>
        <div className={styles.course}><VoitureExemple effet={null} className={styles.voiture} /></div>
      </div>
      <span className={styles.arrivee}>08:34</span>
    </div>
  )
}
