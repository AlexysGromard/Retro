import { useState, type FormEvent } from 'react'
import { demanderPasskey, type Compte } from '../donnees/acces'
import { CODE_INCOMPLET, lireCode } from '../donnees/codes'
import { useDemande } from '../donnees/useDemande'
import styles from '../pages/Compte.module.css'
import { Bouton } from './Bouton'
import { ChampCode } from './ChampCode'
import { Panneau } from './Panneau'

const SANS_PRF = 'Cette passkey ne sait pas ouvrir des données chiffrées : le reste du site marche normalement, mais pas les positions. '
  + 'Ajoutez-en une dans un autre gestionnaire, par exemple le trousseau iCloud ou Google, puis confirmez avec elle.'

/** Positions chiffrées avec une clé que l'utilisateur est seul à pouvoir ouvrir : où elle en est, et quoi faire. */
export function Positions({ compte: { positions, ouvertes, transmissible, passkeys }, onChange }: { compte: Compte; onChange: () => void }) {
  const { enCours, erreur, lancer, annuler } = useDemande()
  const [incapable, setIncapable] = useState(false)
  const [saisie, setSaisie] = useState('')
  const [incomplet, setIncomplet] = useState(false)
  const occupe = enCours !== undefined

  async function confirmer(code?: string) {
    setIncapable(false)
    if (await lancer('connexion', async (annulation) => setIncapable(await demanderPasskey('connexion', annulation, code) === 'sans_prf'))) setSaisie('')
    onChange()
  }

  async function ouvrirAvecCode(evenement: FormEvent) {
    evenement.preventDefault()
    const code = lireCode(saisie)
    setIncomplet(!code)
    if (code) await confirmer(code)
  }

  const bouton = (texte: string) => (
    <div className={styles.boutons}>
      <Bouton disabled={occupe} onClick={() => void confirmer()}>{occupe ? 'En attente de votre appareil…' : texte}</Bouton>
      {occupe && <Bouton discret onClick={annuler}>Annuler</Bouton>}
    </div>
  )
  const sansPositions = passkeys.filter((p) => !p.ouvrePositions)

  return (
    <Panneau titre="Positions" precision={positions === 'sans_cle' ? 'Pas encore enregistrées' : 'Chiffrées'}>
      {positions === 'sans_cle' && (
        <>
          <p className={styles.doux}>
            Rétro n'enregistre pas encore où va votre voiture. Il le fera avec une clé créée ici, que seuls vos passkeys et
            vos codes de récupération ouvrent : même la personne qui héberge Rétro ne pourra pas relire votre historique.
          </p>
          {bouton('Protéger mes positions')}
        </>
      )}
      {positions === 'protegees' && (
        <>
          <p className={styles.doux}>
            Seuls vos passkeys et vos codes de récupération ouvrent votre historique. Rétro ne peut ni le relire, ni le
            retrouver si vous les perdez tous.
          </p>
          {!ouvertes && bouton('Ouvrir mes positions')}
          {ouvertes && transmissible && sansPositions.length > 0 && (
            <>
              <p className={styles.doux}>
                Pas encore ouvertes par : {sansPositions.map((p) => p.nom).join(', ')}. Si cette passkey est utilisable sur
                cet appareil, confirmez avec elle maintenant.
              </p>
              {bouton('Confirmer avec cette passkey')}
            </>
          )}
        </>
      )}
      {positions === 'autre_passkey' && transmissible && (
        <>
          <p className={styles.doux}>
            Vos positions sont ouvertes, mais seulement jusqu'à votre déconnexion. Confirmez pour que votre passkey les ouvre
            aussi la prochaine fois.
          </p>
          {bouton('Confirmer avec ma passkey')}
        </>
      )}
      {positions === 'autre_passkey' && !transmissible && (
        <form className={styles.ouvrir} onSubmit={(e) => void ouvrirAvecCode(e)}>
          <p className={styles.doux}>
            {ouvertes ? 'Vos positions sont ouvertes jusqu\'à votre déconnexion, mais la' : 'La'} passkey de cette connexion ne les
            ouvre pas. Connectez-vous avec une autre, ou tapez un de vos codes de récupération, qui restera valable.
          </p>
          <ChampCode saisie={saisie} onSaisie={setSaisie} occupe={occupe} incomplet={incomplet} erreur="erreur-positions" />
          <div className={styles.boutons}>
            <Bouton type="submit" disabled={occupe}>{occupe ? 'En attente de votre appareil…' : 'Ouvrir avec un code'}</Bouton>
            {occupe && <Bouton discret onClick={annuler}>Annuler</Bouton>}
          </div>
        </form>
      )}
      <p id="erreur-positions" role="alert" className={styles.erreur}>{incomplet ? CODE_INCOMPLET : erreur ?? (incapable && SANS_PRF)}</p>
    </Panneau>
  )
}
