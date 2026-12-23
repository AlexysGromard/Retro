import { useState } from 'react'
import styles from './App.module.css'
import { ApiMuette } from './composants/ApiMuette'
import { lireAcces, seDeconnecter } from './donnees/acces'
import { useActualisation } from './donnees/useActualisation'
import { Accueil } from './pages/Accueil'
import { Vehicule } from './pages/Vehicule'

/** Montre l'accueil ou la voiture, selon que l'on est connecté. Relu chaque minute : une session fermée ramène à l'accueil. */
export function App() {
  const { donnees: acces, erreur, reessayer } = useActualisation('acces', lireAcces)

  if (!acces) {
    return (
      <main className={styles.seul}>
        {erreur ? <ApiMuette onReessayer={reessayer} /> : <p role="status" className={styles.chargement}>Chargement…</p>}
      </main>
    )
  }
  if (!acces.connecte) return <Accueil action={acces.inscriptionOuverte ? 'inscription' : 'connexion'} onFini={reessayer} />
  return (
    <>
      <Vehicule />
      <Deconnexion />
    </>
  )
}

function Deconnexion() {
  const [echec, setEchec] = useState(false)
  // Recharger la page efface aussi les données gardées en mémoire
  const deconnecter = () => seDeconnecter().then(() => location.reload(), () => setEchec(true))
  return (
    <footer className={styles.pied}>
      {echec && <p role="alert">Vous êtes toujours connecté : Rétro ne répond pas. Réessayez.</p>}
      <button type="button" className={styles.deconnexion} onClick={() => void deconnecter()}>Se déconnecter</button>
    </footer>
  )
}
