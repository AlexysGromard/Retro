import { useEffect, useRef, useState } from 'react'
import { Carburant } from '../composants/Carburant'
import { CartePosition } from '../composants/CartePosition'
import { Commandes } from '../composants/Commandes'
import { GraphiqueKilometrage } from '../composants/GraphiqueKilometrage'
import { Heros } from '../composants/Heros'
import { envoyerCommande, etat, historique, trajets, vehicules } from '../donnees/exemple'
import type { Commande } from '../donnees/types'
import styles from './Vehicule.module.css'

/** Durée de l'animation de la silhouette après chaque commande */
const ANIMATION_MS: Record<Commande, number> = { phares: 2800, klaxon: 1600 }

/** Écran principal : la voiture choisie, ses commandes, sa position et son kilométrage. */
export function Vehicule() {
  const maintenant = useMaintenant()
  const [vehiculeId, setVehiculeId] = useState(vehicules[0].id)
  const [effet, setEffet] = useState<Commande | null>(null)
  const minuteur = useRef<ReturnType<typeof setTimeout>>(undefined)
  const vehicule = vehicules.find((v) => v.id === vehiculeId) ?? vehicules[0]

  useEffect(() => () => clearTimeout(minuteur.current), [])

  function animer(commande: Commande) {
    clearTimeout(minuteur.current)
    setEffet(commande)
    minuteur.current = setTimeout(() => setEffet(null), ANIMATION_MS[commande])
  }

  return (
    <main>
      <Heros vehicules={vehicules} vehicule={vehicule} onChoisir={setVehiculeId}
        etat={etat} maintenant={maintenant} effet={effet}>
        <Commandes envoyer={envoyerCommande} onEnvoyee={animer} />
      </Heros>
      <div className={styles.contenu}>
        <CartePosition etat={etat} trajets={trajets} maintenant={maintenant} />
        <div className={styles.colonne}>
          <GraphiqueKilometrage historique={historique} />
          <Carburant etat={etat} />
        </div>
      </div>
      <p className={styles.pied}>Données d'exemple, en attendant le branchement au collecteur.</p>
    </main>
  )
}

/** L'heure actuelle, mise à jour chaque minute pour les « il y a X min » (ENF-21). */
function useMaintenant() {
  const [maintenant, setMaintenant] = useState(() => new Date())
  useEffect(() => {
    const intervalle = setInterval(() => setMaintenant(new Date()), 60_000)
    return () => clearInterval(intervalle)
  }, [])
  return maintenant
}
