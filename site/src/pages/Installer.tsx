import type { ReactNode } from 'react'
import { Bouton } from '../composants/Bouton'
import { Panneau } from '../composants/Panneau'
import { appareil, installee, useInstaller, type Appareil } from '../donnees/installation'
import styles from './Compte.module.css'

const ETAPES: Record<Appareil, { titre: string; etapes: ReactNode[] }> = {
  iphone: {
    titre: 'Sur iPhone et iPad',
    etapes: [
      'Ouvrez Rétro dans Safari, puis touchez le bouton de partage : un carré avec une flèche vers le haut. S\'il n\'est pas visible, touchez d\'abord « … ».',
      <>Choisissez <strong>Sur l'écran d'accueil</strong>.</>,
      <>Si l'iPhone propose de l'ouvrir comme une app web, laissez ce choix activé. Touchez <strong>Ajouter</strong>.</>,
    ],
  },
  android: {
    titre: 'Sur Android',
    etapes: [
      'Ouvrez Rétro dans Chrome, puis touchez le menu « ⋮ », en haut à droite.',
      <>Choisissez <strong>Ajouter à l'écran d'accueil</strong> ou <strong>Installer l'application</strong>.</>,
      'Confirmez. Rétro apparaît avec vos autres applications.',
    ],
  },
  ordinateur: {
    titre: 'Sur un ordinateur',
    etapes: [
      'Dans Chrome ou Edge, cliquez sur l\'icône d\'installation, à droite de la barre d\'adresse.',
      <>Dans Safari sur Mac, choisissez <strong>Fichier</strong>, puis <strong>Ajouter au Dock</strong>.</>,
    ],
  },
}

/** Comment mettre Rétro sur l'écran d'accueil. Lisible sans compte. */
export function Installer() {
  const installer = useInstaller()
  const actuel = appareil()
  // L'appareil utilisé en premier
  const appareils = (Object.keys(ETAPES) as Appareil[]).sort((a, b) => Number(b === actuel) - Number(a === actuel))
  return (
    <main className={styles.page}>
      <a className={styles.retour} href="#">← Retour</a>
      <h1 className={styles.titre}>Installer Rétro</h1>
      <p className={styles.doux}>
        Rétro s'ouvre alors comme une application, depuis son icône et sans barre d'adresse. Rien à télécharger dans un magasin d'applications.
      </p>
      {installee() && <p>Rétro est déjà installé sur cet appareil : vous y êtes.</p>}
      {installer && <div className={styles.boutons}><Bouton onClick={() => void installer()}>Installer sur cet appareil</Bouton></div>}

      {appareils.map((nom) => (
        <Panneau key={nom} titre={ETAPES[nom].titre}>
          <ol className={styles.explications}>
            {ETAPES[nom].etapes.map((etape, i) => <li key={i}>{etape}</li>)}
          </ol>
        </Panneau>
      ))}

      <Panneau titre="Bon à savoir">
        <ul className={styles.explications}>
          <li>Sur iPhone, l'application est séparée de Safari : votre passkey vous sera demandée une première fois. Se déconnecter de l'un ne déconnecte pas l'autre.</li>
          <li>Vos trajets ne sont pas gardés sur l'appareil&nbsp;: il faut du réseau pour les voir.</li>
          <li>Une personne qui a votre téléphone déverrouillé peut ouvrir Rétro. En cas de perte, choisissez <a href="#recuperation">J'ai perdu ma passkey</a> sur un autre appareil et tapez un code de récupération&nbsp;: le téléphone est aussitôt déconnecté. Supprimez ensuite la passkey perdue quand Rétro le demande, sinon elle peut encore servir.</li>
          <li>Les mises à jour sont automatiques.</li>
        </ul>
      </Panneau>
    </main>
  )
}
