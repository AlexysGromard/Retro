import { useEffect, useMemo, useState } from 'react'
import { historiqueInvente } from '../../donnees/demonstration'
import type { Commande } from '../../donnees/types'
import { useVue } from '../../donnees/useVue'
import { Bouton } from '../Bouton'
import { GraphiqueDistances } from '../GraphiqueDistances'
import { VoitureExemple } from '../VoitureExemple'
import styles from './Demos.module.css'

/** Le vrai graphique de Rétro, avec des kilomètres inventés. */
export function Distances() {
  const { element, vue } = useVue<HTMLDivElement>()
  const [maintenant] = useState(() => new Date())
  const historique = useMemo(() => historiqueInvente(maintenant), [maintenant])
  return <div ref={element} data-vue={vue} className={styles.distances}><GraphiqueDistances historique={historique} maintenant={maintenant} /></div>
}

export function Plein() {
  const { element, vue } = useVue<HTMLDivElement>()
  return (
    <div ref={element} data-vue={vue} className={styles.carte}>
      <h3>Vos pleins, reconnus tout seuls</h3>
      <p className={styles.doux}>La jauge remonte : Rétro estime les litres, la station et le prix, avec les tarifs publics.</p>
      <div aria-hidden="true" className={styles.jauge}><span /></div>
      <p className={styles.plein}><strong>+ 32 L</strong> 55,84 € <span className={styles.doux}>à 1,745 €/L</span></p>
    </div>
  )
}

/** Durée de l'animation, comme sur la vraie page (Heros.tsx) */
const EFFET_MS = 3000

/** Seulement une animation : rien n'est envoyé. */
export function Reperer() {
  const [effet, setEffet] = useState<Commande | null>(null)
  useEffect(() => {
    if (!effet) return
    const minuteur = setTimeout(() => setEffet(null), EFFET_MS)
    return () => clearTimeout(minuteur)
  }, [effet])
  return (
    <div className={`${styles.carte} ${styles.reperer}`}>
      <h3>Retrouvez-la sur un parking</h3>
      <p>Faites clignoter ses phares ou klaxonnez, si votre voiture le permet.</p>
      <VoitureExemple effet={effet} className={styles.voiture} />
      <div className={styles.boutons}>
        <Bouton discret disabled={effet !== null} onClick={() => setEffet('phares')}>Essayer les phares</Bouton>
        <Bouton discret disabled={effet !== null} onClick={() => setEffet('klaxon')}>Le klaxon</Bouton>
      </div>
      <p className={styles.note}>Démonstration muette : aucune voiture ne reçoit rien.</p>
    </div>
  )
}
