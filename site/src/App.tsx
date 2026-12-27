import { useEffect, useState } from 'react'
import styles from './App.module.css'
import { ApiMuette } from './composants/ApiMuette'
import { lireAcces, seDeconnecter, type CodesCrees } from './donnees/acces'
import { oublierCle } from './donnees/cle'
import { installee } from './donnees/installation'
import { ecouterDepart } from './donnees/onglets'
import { lirePlage } from './donnees/plage'
import { useActualisation } from './donnees/useActualisation'
import { useAncre } from './donnees/useAncre'
import { Accueil } from './pages/Accueil'
import { Codes } from './pages/Codes'
import { Compte } from './pages/Compte'
import { Donnees } from './pages/Donnees'
import { Installer } from './pages/Installer'
import { MyRenault } from './pages/MyRenault'
import { Presentation } from './pages/Presentation'
import { Vehicule } from './pages/Vehicule'

/** Montre la présentation, la voiture ou le compte. L'accès est relu chaque minute : une session fermée ramène à la présentation. */
export function App() {
  const { donnees: acces, erreur, reessayer } = useActualisation('acces', lireAcces)
  const [codes, setCodes] = useState<CodesCrees>()
  const ancre = useAncre()
  // Chaque page s'ouvre en haut, mais changer la période des trajets reste sur la même
  const page = ancre === '#derniers' || lirePlage(ancre) ? '' : ancre
  useEffect(() => { scrollTo(0, 0) }, [page, codes])
  // Une fois connecté, l'adresse ne garde pas l'écran de connexion, ni « Votre compte est supprimé » qui parle d'un autre compte
  const connecte = acces?.connecte
  useEffect(() => { if (connecte && ['#supprime', '#connexion'].includes(ancre)) location.replace('#') }, [connecte, ancre])
  // Session fermée ou expirée : ce navigateur ne doit plus pouvoir lire les positions
  useEffect(() => { if (connecte === false) void oublierCle() }, [connecte])
  // Un autre onglet s'est déconnecté : tout cacher aussitôt, puis recharger la page pour vider sa mémoire. Un visiteur n'a rien à cacher.
  const [parti, setParti] = useState(false)
  useEffect(() => (connecte === false ? undefined : ecouterDepart(() => setParti(true))), [connecte])
  useEffect(() => { if (parti && !codes) location.reload() }, [parti, codes])

  // Avant tout le reste : ces codes ne pourront plus être affichés
  if (codes) return <Codes creation={codes} onFini={() => { setCodes(undefined); reessayer() }} />
  if (parti) return <main className={styles.seul}><p role="status" className={styles.chargement}>Chargement…</p></main>
  // Lisible avant de créer un compte
  if (ancre === '#donnees') return <Donnees />
  if (ancre === '#installer') return <Installer />
  if (!acces) {
    return (
      <main className={styles.seul}>
        {erreur ? <ApiMuette onReessayer={reessayer} /> : <p role="status" className={styles.chargement}>Chargement…</p>}
      </main>
    )
  }
  // Aussi avec une session ouverte, quand sa passkey est perdue
  if (ancre === '#recuperation') return <Accueil etape="recuperation" onFini={reessayer} />
  if (ancre === '#presentation') return <Presentation connecte={acces.connecte} onFini={reessayer} />
  if (!acces.connecte) {
    if (ancre === '#inscription') return <Accueil etape="inscription" onFini={reessayer} onCodes={setCodes} />
    if (ancre === '#connexion' || ancre === '#supprime') return <Accueil etape="connexion" supprime={ancre === '#supprime'} onFini={reessayer} />
    return <Presentation connecte={false} onFini={reessayer} />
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
      {acces.aVerifier && (
        <p className={styles.rappel}>
          Un code de récupération a rouvert votre compte. Un appareil perdu ou volé peut encore l'ouvrir. <a href="#compte">Vérifier mes passkeys</a>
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

function Pied() {
  const [echec, setEchec] = useState(false)
  // Recharger la page efface aussi les données gardées en mémoire
  const deconnecter = () => seDeconnecter().then(() => location.reload(), () => setEchec(true))
  return (
    <footer className={styles.pied}>
      {echec && <p role="alert">Vous êtes toujours connecté : Rétro ne répond pas. Réessayez.</p>}
      <a className={styles.lien} href="#my-renault">Mes voitures</a>
      <a className={styles.lien} href="#compte">Mon compte</a>
      {!installee() && <a className={styles.lien} href="#installer">Installer l'application</a>}
      <a className={styles.lien} href="#presentation">Présentation de Rétro</a>
      <a className={styles.lien} href="#donnees">Vos données et mentions légales</a>
      <button type="button" className={styles.lien} onClick={() => void deconnecter()}>Se déconnecter</button>
    </footer>
  )
}
