import { useState } from 'react'
import { adresseImage } from '../donnees/api'
import type { Vehicule } from '../donnees/types'
import { Silhouette } from './Silhouette'
import styles from './Voiture.module.css'

/** La voiture telle que My Renault la montre, ou une silhouette s'il n'en donne pas d'image. Le nom est écrit à côté. */
export function Voiture({ vehicule, className }: { vehicule: Vehicule; className?: string }) {
  const [etat, setEtat] = useState<'attente' | 'affichee' | 'illisible'>('attente')
  if (!vehicule.image || etat === 'illisible') return <Silhouette effet={null} className={className} />
  return (
    <div className={`${styles.voiture} ${className ?? ''}`}>
      <img src={adresseImage(vehicule.id)} alt="" width={896} height={504} decoding="async" fetchPriority="low"
        className={etat === 'affichee' ? styles.affichee : undefined}
        onLoad={() => setEtat('affichee')} onError={() => setEtat('illisible')} />
    </div>
  )
}
