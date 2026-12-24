import { useState, type ReactNode } from 'react'
import { demanderPasskey } from '../donnees/acces'
import { useDemande } from '../donnees/useDemande'
import styles from '../pages/Compte.module.css'
import { Bouton } from './Bouton'
import { Panneau } from './Panneau'

/**
 * Action qui efface quelque chose : dit d'abord ce qui sera perdu, puis redemande toujours la passkey.
 * `agir` reçoit le choix de fermer aussi les sessions chez Renault, proposé si `sessions` est vrai.
 */
export function Depart({ titre, resume, action, sessions, agir, onFini, onEchec, children }: {
  titre: string
  resume: string
  action: string
  sessions: boolean
  agir: (fermerSessions: boolean) => Promise<void>
  onFini: (fermerSessions: boolean) => void
  /** La réponse a pu se perdre : la page relit l'état */
  onEchec: () => void
  /** Ce qui sera perdu, montré avant de confirmer */
  children: ReactNode
}) {
  const [ouvert, setOuvert] = useState(false)
  const [fermer, setFermer] = useState(true)
  const { enCours, erreur, lancer, annuler } = useDemande()
  const occupe = enCours !== undefined

  async function confirmer() {
    // En deux fois : « Annuler » n'est proposé que tant que rien n'est effacé
    const choix = sessions && fermer
    if (await lancer('connexion', (annulation) => demanderPasskey('connexion', annulation)) && await lancer('modification', () => agir(choix))) onFini(choix)
    else onEchec()
  }

  return (
    <Panneau titre={titre}>
      <p className={styles.doux}>{resume}</p>
      {ouvert && (
        <div className={styles.depart}>
          {children}
          {sessions && (
            <label className={styles.choix}>
              <input type="checkbox" checked={fermer} disabled={occupe} onChange={(e) => setFermer(e.target.checked)} />
              <span>
                Demander aussi à Renault de fermer mes sessions
                <small className={styles.doux}>
                  L'application My Renault de votre téléphone pourra vous demander de vous reconnecter. Rétro garde l'accès
                  chiffré jusqu'à la réponse de Renault, 24 heures au plus.
                </small>
              </span>
            </label>
          )}
        </div>
      )}
      <div className={styles.boutons}>
        {ouvert
          ? <Bouton disabled={occupe} onClick={() => void confirmer()}>{enCours === 'connexion' ? 'En attente de votre appareil…' : occupe ? 'Patientez…' : action}</Bouton>
          : <Bouton discret onClick={() => setOuvert(true)}>{titre}</Bouton>}
        {ouvert && enCours === 'connexion' && <Bouton discret onClick={annuler}>Annuler</Bouton>}
        {ouvert && !occupe && <Bouton discret onClick={() => setOuvert(false)}>Ne rien changer</Bouton>}
      </div>
      <p role="alert" className={styles.erreur}>{ouvert && erreur}</p>
    </Panneau>
  )
}
