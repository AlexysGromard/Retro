import { useEffect, useState } from 'react'
import { releveAncien } from '../donnees/fraicheur'
import type { Commande, EtatVehicule, Vehicule } from '../donnees/types'
import { ilYa, nombre } from '../format'
import { Commandes } from './Commandes'
import styles from './Heros.module.css'
import { Voiture } from './Voiture'

/** Durée de l'animation d'une commande envoyée */
const EFFET_MS = 3000

/** Haut de l'écran : choix du véhicule, kilométrage, commandes et image de la voiture. */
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
  const [effet, setEffet] = useState<{ vehicule: number; commande: Commande } | null>(null)
  useEffect(() => {
    if (!effet) return
    const minuteur = setTimeout(() => setEffet(null), EFFET_MS)
    return () => clearTimeout(minuteur)
  }, [effet])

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
          {vehicule.connecte && (
            <Commandes key={vehicule.id} vehiculeId={vehicule.id} onEnvoyee={(commande) => setEffet({ vehicule: vehicule.id, commande })} />
          )}
        </div>
        <Voiture key={vehicule.id} vehicule={vehicule} className={styles.voiture}
          effet={effet?.vehicule === vehicule.id ? effet.commande : null} />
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
  else if (etat === null) texte = 'Premier relevé en attente. S\'il ne vient pas d\'ici une minute, la collecte est peut-être arrêtée.'
  else texte = `${etat.kilometrage == null ? 'Kilométrage non transmis. ' : ''}Relevé ${ilYa(etat.releveLe, maintenant)}`
  const ancien = etat != null && releveAncien(etat, maintenant)

  return (
    <>
      <p className={styles.fraicheur}>{texte}</p>
      {ancien && <p className={styles.ancien}>Le collecteur est peut-être arrêté.</p>}
    </>
  )
}
