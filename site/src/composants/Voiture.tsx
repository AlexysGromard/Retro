import { useState } from 'react'
import { adresseImage } from '../donnees/api'
import type { Commande, Vehicule } from '../donnees/types'
import { Silhouette } from './Silhouette'
import styles from './Voiture.module.css'

/**
 * La voiture telle que My Renault la montre, ou une silhouette s'il n'en donne pas d'image. Le nom est écrit à côté.
 * `effet` : commande qui vient d'être envoyée (EF-31).
 */
export function Voiture({ vehicule, effet, className }: { vehicule: Vehicule; effet: Commande | null; className?: string }) {
  const [affichee, setAffichee] = useState(false)
  // La liste des voitures est relue régulièrement : une image qui n'a pas pu être chargée est alors redemandée
  const [illisible, setIllisible] = useState<Vehicule>()
  if (!vehicule.image || illisible === vehicule) return <Silhouette effet={effet} className={className} />
  return (
    <div className={`${styles.voiture} ${className ?? ''}`}>
      {/* La place des phares dépend du modèle : la lumière et les ondes partent de derrière la voiture */}
      {effet && <div aria-hidden="true" className={styles[effet]}><i /><i /><i /></div>}
      <img src={adresseImage(vehicule.id)} alt="" width={896} height={504} decoding="async" fetchPriority="low"
        className={`${affichee ? styles.affichee : ''} ${effet === 'phares' ? styles.eclairee : ''}`}
        onLoad={() => setAffichee(true)} onError={() => setIllisible(vehicule)} />
    </div>
  )
}
