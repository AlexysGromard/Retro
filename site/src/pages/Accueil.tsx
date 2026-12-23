import { useState } from 'react'
import { Silhouette } from '../composants/Silhouette'
import { expliquer, ouvrirSession, type Action } from '../donnees/acces'
import styles from './Accueil.module.css'

const TEXTES = {
  inscription: {
    titre: 'Créez votre compte',
    explication: 'Votre appareil va enregistrer une passkey. Vous l\'ouvrirez avec votre empreinte, votre visage ou le code de l\'appareil : Rétro ne demande ni mot de passe ni adresse e-mail.',
    bouton: 'Créer mon compte',
  },
  connexion: {
    titre: 'Content de vous revoir',
    explication: 'Connectez-vous avec la passkey enregistrée sur votre appareil.',
    bouton: 'Se connecter',
  },
}

/** Seul écran visible sans être connecté. */
export function Accueil({ action, onFini }: { action: Action; onFini: () => void }) {
  const [essai, setEssai] = useState<AbortController>()
  const [erreur, setErreur] = useState<string>()
  const textes = TEXTES[action]

  async function continuer() {
    const nouvel = new AbortController()
    setEssai(nouvel)
    setErreur(undefined)
    let echec: string | undefined
    try {
      await ouvrirSession(action, nouvel.signal)
    } catch (e) {
      echec = expliquer(e, action)
    }
    // Un essai annulé ne change plus rien à l'écran : un autre a pu commencer
    if (!nouvel.signal.aborted) {
      setEssai(undefined)
      setErreur(echec)
    }
    // Même après un échec : le compte a pu être créé juste avant une coupure du réseau
    onFini()
  }

  // L'écran redevient libre tout de suite, même si l'appareil ne répond pas à l'annulation
  function annuler() {
    essai?.abort()
    setEssai(undefined)
  }

  return (
    <main className={styles.accueil}>
      <div className={styles.contenu}>
        <p className={styles.marque}>Rétro</p>
        <Silhouette effet={null} className={styles.voiture} />
        <div className={styles.texte}>
          <h1 className={styles.titre}>{textes.titre}</h1>
          <p className={styles.explication}>{textes.explication}</p>
          {action === 'inscription' && (
            <p className={styles.explication}>Gardez-la précieusement : on ne peut pas encore retrouver un compte sans sa passkey.</p>
          )}
          <div className={styles.actions}>
            <button type="button" className={styles.bouton} disabled={essai !== undefined} onClick={() => void continuer()}>
              {essai ? 'En attente de votre appareil…' : textes.bouton}
            </button>
            {essai && <button type="button" className={styles.annuler} onClick={annuler}>Annuler</button>}
          </div>
          <p role="alert" className={styles.erreur}>{erreur}</p>
        </div>
      </div>
    </main>
  )
}
