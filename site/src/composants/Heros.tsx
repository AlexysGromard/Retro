import type { EtatVehicule, Vehicule } from '../donnees/types'
import { ilYa, nombre } from '../format'
import styles from './Heros.module.css'
import { Silhouette } from './Silhouette'

/** Au-delà d'une heure, plusieurs relevés ont été manqués : le collecteur en fait un toutes les 10 minutes */
const ANCIEN_MS = 3_600_000

/** Haut de l'écran : choix du véhicule, kilométrage et silhouette de la voiture. */
export function Heros({ vehicules, vehicule, onChoisir, etat, erreur, maintenant }: {
  vehicules: Vehicule[]
  vehicule: Vehicule
  onChoisir: (id: number) => void
  /** undefined pendant le chargement, null si le véhicule n'a aucun relevé */
  etat: EtatVehicule | null | undefined
  /** true si l'état n'a pas pu être chargé */
  erreur: boolean
  maintenant: Date
}) {
  return (
    <section className={styles.heros} aria-label="Voiture">
      <div aria-hidden="true" className={styles.ciel} />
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
          {etat?.kilometrage != null && <p className={styles.kilometrage}>{nombre(etat.kilometrage)} <span>km</span></p>}
          <Fraicheur vehicule={vehicule} etat={etat} erreur={erreur} maintenant={maintenant} />
        </div>
        <Silhouette effet={null} className={styles.voiture} />
      </div>
    </section>
  )
}

/** Âge du dernier relevé (ENF-21), ou la raison pour laquelle il n'y en a pas. */
function Fraicheur({ vehicule, etat, erreur, maintenant }: {
  vehicule: Vehicule; etat: EtatVehicule | null | undefined; erreur: boolean; maintenant: Date
}) {
  let texte: string
  if (!vehicule.connecte) texte = 'Cette voiture ne transmet pas de données.'
  else if (erreur) texte = 'Données indisponibles'
  else if (etat === undefined) texte = 'Chargement…'
  else if (etat === null) texte = 'Aucun relevé pour cette voiture.'
  else texte = `${etat.kilometrage == null ? 'Kilométrage non transmis. ' : ''}Relevé ${ilYa(etat.releveLe, maintenant)}`
  const ancien = etat != null && maintenant.getTime() - etat.releveLe.getTime() > ANCIEN_MS

  return (
    <>
      <p className={styles.fraicheur}>{texte}</p>
      {ancien && <p className={styles.ancien}>Le collecteur est peut-être arrêté.</p>}
    </>
  )
}
