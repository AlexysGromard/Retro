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
export function Depart({ titre, resume, action, compte, sessions, agir, onFini, onEchec, children }: {
  titre: string
  resume: string
  action: string
  /** Identifiant affiché : la passkey choisie peut en ouvrir un autre */
  compte: string
  sessions: boolean
  agir: (compte: string, fermerSessions: boolean) => Promise<void>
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
    if (await lancer('connexion', (annulation) => demanderPasskey('connexion', annulation)) && await lancer('modification', () => agir(compte, choix))) onFini(choix)
    else onEchec()
  }

  return (
    <Panneau titre={titre}>
      <p className={styles.doux}>{resume}</p>
      {ouvert && (
        <div className={styles.depart}>
          {children}
          <p>Compte Rétro concerné : <strong>{compte}</strong></p>
          {sessions && (
            <label className={styles.choix}>
              <input type="checkbox" checked={fermer} disabled={occupe} onChange={(e) => setFermer(e.target.checked)} />
              <span>
                Demander aussi à Renault de fermer mes sessions
                <small className={styles.doux}>
                  L'application My Renault de votre téléphone pourra vous demander de vous reconnecter, comme tout
                  autre compte Rétro relié au même compte My Renault. Rétro garde l'accès chiffré jusqu'à la réponse de
                  Renault, et l'efface après 24 heures d'essais.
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
