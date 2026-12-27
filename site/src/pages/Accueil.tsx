import { useState, type FormEvent } from 'react'
import { Bouton } from '../composants/Bouton'
import { ChampCode } from '../composants/ChampCode'
import { Marque } from '../composants/Marque'
import { VoitureExemple } from '../composants/VoitureExemple'
import { creerCodes, demanderPasskey, seConnecter, type CodesCrees } from '../donnees/acces'
import { CODE_INCOMPLET, lireCode } from '../donnees/codes'
import { useDemande } from '../donnees/useDemande'
import styles from './Accueil.module.css'

interface Inscrire { onFini: () => void; onCodes: (codes: CodesCrees) => void }

/**
 * Créer un compte, se connecter ou le retrouver. Sans être connecté, on peut aussi lire Presentation.tsx et Donnees.tsx.
 * `onFini` est appelé après chaque essai, même raté : le compte a pu être créé juste avant une coupure du réseau.
 */
export function Accueil(props: ({ etape: 'inscription' } & Inscrire) | { etape: 'connexion' | 'recuperation'; supprime?: boolean; onFini: () => void }) {
  return (
    <main className={styles.accueil}>
      <div className={styles.contenu}>
        <a href="#" className={styles.marque}><Marque /></a>
        <div className={styles.voiture}><VoitureExemple effet={null} /></div>
        <div className={styles.texte}>
          {props.etape === 'inscription' && <Inscription onFini={props.onFini} onCodes={props.onCodes} />}
          {props.etape === 'connexion' && <Connexion supprime={props.supprime} onFini={props.onFini} />}
          {props.etape === 'recuperation' && <Recuperation onFini={props.onFini} />}
          <a className={styles.lien} href="#donnees">Vos données et mentions légales</a>
        </div>
      </div>
    </main>
  )
}

function Inscription({ onFini, onCodes }: Inscrire) {
  const { enCours, erreur, lancer, annuler } = useDemande()

  async function inscrire() {
    await lancer('inscription', async (annulation) => {
      const ouverture = await demanderPasskey('inscription', annulation)
      location.hash = 'compte'
      // Si la passkey peut encore donner la clé des positions, la page du compte le propose d'abord : ces codes ne
      // l'ouvriraient pas. En cas d'échec, l'écran principal rappelle que les codes manquent.
      if (ouverture !== 'fermees') await creerCodes().then(onCodes, () => undefined)
    })
    onFini()
  }

  return (
    <>
      <h1 className={styles.titre}>Créez votre compte</h1>
      <p className={styles.explication}>
        Votre appareil va enregistrer une passkey. Vous l'ouvrirez avec votre empreinte, votre visage ou le code de
        l'appareil : Rétro ne demande ni mot de passe ni adresse e-mail.
      </p>
      <p className={styles.explication}>
        Rétro vous donnera ensuite des codes de récupération. Si vous perdez à la fois vos passkeys et ces codes, vous
        perdez votre compte et l'historique de vos positions : il est chiffré, et personne d'autre ne peut l'ouvrir.
      </p>
      <div className={styles.actions}>
        <Bouton disabled={enCours !== undefined} onClick={() => void inscrire()}>{enCours ? 'En attente de votre appareil…' : 'Créer mon compte'}</Bouton>
        {enCours && <Bouton discret onClick={annuler}>Annuler</Bouton>}
      </div>
      <p role="alert" className={styles.erreur}>{erreur}</p>
      {!enCours && <a className={styles.lien} href="#connexion">J'ai déjà un compte</a>}
    </>
  )
}

function Connexion({ supprime, onFini }: { supprime?: boolean; onFini: () => void }) {
  const { enCours, erreur, lancer, annuler } = useDemande()

  async function connecter() {
    await lancer('connexion', seConnecter)
    onFini()
  }

  return (
    <>
      <h1 className={styles.titre}>{supprime ? 'Votre compte est supprimé' : 'Bienvenue'}</h1>
      <p className={styles.explication}>
        {supprime
          ? 'Rétro a effacé vos données. Votre appareil garde encore la passkey, qui n\'ouvre plus rien : vous pouvez la supprimer dans ses réglages de mots de passe.'
          : 'Retrouvez les trajets et le kilométrage de votre voiture. Pour votre première visite, créez un compte : les autres comptes ne verront pas vos voitures.'}
      </p>
      <div className={styles.actions}>
        <Bouton disabled={enCours !== undefined} onClick={() => void connecter()}>{enCours ? 'En attente de votre appareil…' : 'Se connecter'}</Bouton>
        {enCours
          ? <Bouton discret onClick={annuler}>Annuler</Bouton>
          : <Bouton discret onClick={() => { location.hash = 'inscription' }}>Créer un compte</Bouton>}
      </div>
      <p role="alert" className={styles.erreur}>{erreur}</p>
      {!enCours && <a className={styles.lien} href="#recuperation">J'ai perdu ma passkey</a>}
    </>
  )
}

function Recuperation({ onFini }: { onFini: () => void }) {
  const { enCours, erreur, lancer, annuler } = useDemande()
  const [saisie, setSaisie] = useState('')
  const [incomplet, setIncomplet] = useState(false)

  async function recuperer(evenement: FormEvent) {
    evenement.preventDefault()
    const code = lireCode(saisie)
    setIncomplet(!code)
    if (!code) return
    if (await lancer('recuperation', (annulation) => demanderPasskey('recuperation', annulation, code))) location.hash = 'compte'
    onFini()
  }

  return (
    <form onSubmit={(e) => void recuperer(e)}>
      <h1 className={styles.titre}>Retrouvez votre compte</h1>
      <p className={styles.explication}>
        Tapez un de vos codes de récupération, puis créez une nouvelle passkey. Le code ne pourra plus servir, et vos
        autres appareils seront déconnectés.
      </p>
      <ChampCode saisie={saisie} onSaisie={setSaisie} occupe={enCours !== undefined} incomplet={incomplet} erreur="erreur" autoFocus />
      <div className={styles.actions}>
        <Bouton type="submit" disabled={enCours !== undefined}>{enCours ? 'En attente de votre appareil…' : 'Créer une passkey'}</Bouton>
        {enCours && <Bouton discret onClick={annuler}>Annuler</Bouton>}
      </div>
      <p id="erreur" role="alert" className={styles.erreur}>
        {incomplet ? CODE_INCOMPLET : erreur}
      </p>
      {!enCours && <a className={styles.lien} href="#">Retour</a>}
    </form>
  )
}
