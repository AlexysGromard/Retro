import type { EtatVehicule } from '../donnees/types'
import { nombre } from '../format'
import styles from './Carburant.module.css'
import { Panneau } from './Panneau'

/** Autonomie et carburant restant, tels que la voiture les estime. Masqué si elle ne les transmet pas (EF-42). */
export function Carburant({ etat }: { etat: EtatVehicule }) {
  if (etat.autonomieKm == null && etat.carburantL == null) return null
  return (
    <Panneau titre="Carburant" precision="Estimé par la voiture">
      <div className={styles.chiffres}>
        {etat.autonomieKm != null && (
          <div>
            <p className={styles.etiquette}>Autonomie</p>
            <p className={styles.valeur}>{nombre(etat.autonomieKm)} <span>km</span></p>
          </div>
        )}
        {etat.carburantL != null && (
          <div>
            <p className={styles.etiquette}>Dans le réservoir</p>
            <p className={styles.valeur}>{nombre(etat.carburantL)} <span>L</span></p>
          </div>
        )}
      </div>
    </Panneau>
  )
}
