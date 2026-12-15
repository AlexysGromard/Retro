import type { ReactNode } from 'react'
import type { Commande, EtatVehicule, Vehicule } from '../donnees/types'
import { ilYa, nombre } from '../format'
import styles from './Heros.module.css'
import { Silhouette } from './Silhouette'

/** Haut de l'écran : choix du véhicule, kilométrage, silhouette de la voiture et commandes. */
export function Heros({ vehicules, vehicule, onChoisir, etat, maintenant, effet, children }: {
  vehicules: Vehicule[]
  vehicule: Vehicule
  onChoisir: (id: number) => void
  etat: EtatVehicule
  maintenant: Date
  effet: Commande | null
  /** Les commandes, placées sous le kilométrage */
  children: ReactNode
}) {
  return (
    <section className={styles.heros} aria-label="Voiture">
      <div aria-hidden="true" className={`${styles.ciel} ${effet === 'phares' ? styles.nuit : ''}`} />
      <div className={styles.contenu}>
        <div role="group" aria-label="Véhicules du compte" className={styles.vehicules}>
          {vehicules.map((v) => (
            <button key={v.id} type="button" disabled={!v.connecte} aria-pressed={v.id === vehicule.id}
              className={styles.vehicule} onClick={() => onChoisir(v.id)}>
              {v.connecte ? v.modele : `${v.modele} · non connectée`}
            </button>
          ))}
        </div>
        <div className={styles.infos}>
          <h1 className={styles.nom}>{vehicule.modele}</h1>
          <p className={styles.kilometrage}>{nombre(etat.kilometrage)} <span>km</span></p>
          <p className={styles.fraicheur}>Relevé {ilYa(etat.releveLe, maintenant)}</p>
        </div>
        <Silhouette effet={effet} className={styles.voiture} />
        <div className={styles.commandes}>{children}</div>
      </div>
    </section>
  )
}
