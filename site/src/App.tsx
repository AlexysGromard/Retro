import { useEffect, useState, useSyncExternalStore } from 'react'
import styles from './App.module.css'
import { ApiMuette } from './composants/ApiMuette'
import { lireAcces, seDeconnecter, type CodesCrees } from './donnees/acces'
import { oublierCle } from './donnees/cle'
import { useActualisation } from './donnees/useActualisation'
import { Accueil } from './pages/Accueil'
import { Codes } from './pages/Codes'
import { Compte } from './pages/Compte'
import { Donnees } from './pages/Donnees'
import { MyRenault } from './pages/MyRenault'
import { Vehicule } from './pages/Vehicule'

/** Montre l'accueil, la voiture ou le compte. L'accès est relu chaque minute : une session fermée ramène à l'accueil. */
export function App() {
  const { donnees: acces, erreur, reessayer } = useActualisation('acces', lireAcces)
  const [codes, setCodes] = useState<CodesCrees>()
  const ancre = useAncre()
  // Chaque page s'ouvre en haut
  useEffect(() => { scrollTo(0, 0) }, [ancre, codes])
  // Le message « Votre compte est supprimé » ne concerne pas le compte ouvert ensuite
  const connecte = acces?.connecte
  useEffect(() => { if (connecte && ancre === '#supprime') history.replaceState(null, '', location.pathname) }, [connecte, ancre])
  // Session fermée ou expirée : ce navigateur ne doit plus pouvoir lire les positions
  useEffect(() => { if (connecte === false) void oublierCle() }, [connecte])

  // Avant tout le reste : ces codes ne pourront plus être affichés
  if (codes) return <Codes creation={codes} onFini={() => { setCodes(undefined); reessayer() }} />
  // Lisible avant de créer un compte
  if (ancre === '#donnees') return <Donnees />
  if (!acces) {
    return (
      <main className={styles.seul}>
        {erreur ? <ApiMuette onReessayer={reessayer} /> : <p role="status" className={styles.chargement}>Chargement…</p>}
      </main>
    )
  }
  // Aussi avec une session ouverte, quand sa passkey est perdue
  if (ancre === '#recuperation') return <Accueil etape="recuperation" onFini={reessayer} />
  if (!acces.connecte) {
    return ancre === '#inscription'
      ? <Accueil etape="inscription" onFini={reessayer} onCodes={setCodes} />
      : <Accueil etape="connexion" supprime={ancre === '#supprime'} onFini={reessayer} />
  }
  if (ancre === '#compte') return <Compte renault={acces.renault} onCodes={setCodes} onChange={reessayer} />
  if (ancre === '#my-renault') return <MyRenault onChange={reessayer} />
  return (
    <>
      {acces.positions === 'sans_cle' && (
        <p className={styles.rappel}>
          Rétro n'enregistre pas encore vos positions : il faut d'abord les protéger avec votre passkey. <a href="#compte">Protéger mes positions</a>
        </p>
      )}
      {acces.sansCodes && (
        <p className={styles.rappel}>
          Sans codes de récupération en lieu sûr, perdre votre passkey vous ferait perdre votre compte et vos positions. <a href="#compte">Créer mes codes</a>
        </p>
      )}
      <Vehicule renault={acces.renault} positions={acces.positions} />
      <Pied />
    </>
  )
}

/** Partie de l'adresse après « # », qui choisit la page : le bouton « précédent » du navigateur marche. */
function useAncre() {
  return useSyncExternalStore((prevenir) => {
    addEventListener('hashchange', prevenir)
    return () => removeEventListener('hashchange', prevenir)
  }, () => location.hash)
}

function Pied() {
  const [echec, setEchec] = useState(false)
  // Recharger la page efface aussi les données gardées en mémoire
  const deconnecter = () => seDeconnecter().then(() => location.reload(), () => setEchec(true))
  return (
    <footer className={styles.pied}>
      {echec && <p role="alert">Vous êtes toujours connecté : Rétro ne répond pas. Réessayez.</p>}
      <a className={styles.lien} href="#my-renault">Mes voitures</a>
      <a className={styles.lien} href="#compte">Mon compte</a>
      <a className={styles.lien} href="#donnees">Vos données et mentions légales</a>
      <button type="button" className={styles.lien} onClick={() => void deconnecter()}>Se déconnecter</button>
    </footer>
  )
}
