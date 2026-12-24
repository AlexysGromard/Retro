import { useState } from 'react'
import { adresseImage } from '../donnees/api'
import type { Vehicule } from '../donnees/types'
import { Silhouette } from './Silhouette'
import styles from './Voiture.module.css'

/** La voiture telle que My Renault la montre, ou une silhouette s'il n'en donne pas d'image. Le nom est écrit à côté. */
export function Voiture({ vehicule, className }: { vehicule: Vehicule; className?: string }) {
  const [affichee, setAffichee] = useState(false)
  // La liste des voitures est relue régulièrement : une image qui n'a pas pu être chargée est alors redemandée
  const [illisible, setIllisible] = useState<Vehicule>()
  if (!vehicule.image || illisible === vehicule) return <Silhouette effet={null} className={className} />
  return (
    <div className={`${styles.voiture} ${className ?? ''}`}>
      <img src={adresseImage(vehicule.id)} alt="" width={896} height={504} decoding="async" fetchPriority="low"
        className={affichee ? styles.affichee : undefined}
        onLoad={() => setAffichee(true)} onError={() => setIllisible(vehicule)} />
    </div>
  )
}
