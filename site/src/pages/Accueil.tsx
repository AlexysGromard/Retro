import { useState, type FormEvent } from 'react'
import { Bouton } from '../composants/Bouton'
import { Silhouette } from '../composants/Silhouette'
import { creerCodes, demanderPasskey, recupererCompte, type CodesCrees } from '../donnees/acces'
import { lireCode } from '../donnees/codes'
import { useDemande } from '../donnees/useDemande'
import styles from './Accueil.module.css'

interface Inscrire { onFini: () => void; onCodes: (codes: CodesCrees) => void }

/**
 * Seul écran visible sans être connecté.
 * `onFini` est appelé après chaque essai, même raté : le compte a pu être créé juste avant une coupure du réseau.
 */
export function Accueil(props: ({ etape: 'inscription' } & Inscrire) | { etape: 'connexion' | 'recuperation'; supprime?: boolean; onFini: () => void }) {
  return (
    <main className={styles.accueil}>
      <div className={styles.contenu}>
        <p className={styles.marque}>Rétro</p>
        <Silhouette effet={null} className={styles.voiture} />
        <div className={styles.texte}>
          {props.etape === 'inscription' && <Inscription onFini={props.onFini} onCodes={props.onCodes} />}
          {props.etape === 'connexion' && <Connexion supprime={props.supprime} onFini={props.onFini} />}
          {props.etape === 'recuperation' && <Recuperation onFini={props.onFini} />}
        </div>
      </div>
    </main>
  )
}

function Inscription({ onFini, onCodes }: Inscrire) {
  const { enCours, erreur, lancer, annuler } = useDemande()

  async function inscrire() {
    await lancer('inscription', async (annulation) => {
      await demanderPasskey('inscription', annulation)
      location.hash = 'compte'
      // En cas d'échec, l'écran principal propose de les créer
      await creerCodes().then(onCodes, () => undefined)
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
        perdez votre compte et l'historique de vos positions.
      </p>
      <div className={styles.actions}>
        <Bouton disabled={enCours !== undefined} onClick={() => void inscrire()}>{enCours ? 'En attente de votre appareil…' : 'Créer mon compte'}</Bouton>
        {enCours && <Bouton discret onClick={annuler}>Annuler</Bouton>}
      </div>
      <p role="alert" className={styles.erreur}>{erreur}</p>
      {!enCours && <a className={styles.lien} href="#">J'ai déjà un compte</a>}
    </>
  )
}

function Connexion({ supprime, onFini }: { supprime?: boolean; onFini: () => void }) {
  const { enCours, erreur, lancer, annuler } = useDemande()

  async function connecter() {
    await lancer('connexion', (annulation) => demanderPasskey('connexion', annulation))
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
    if (await lancer('recuperation', (annulation) => recupererCompte(code, annulation))) location.hash = 'compte'
    onFini()
  }

  return (
    <form onSubmit={(e) => void recuperer(e)}>
      <h1 className={styles.titre}>Retrouvez votre compte</h1>
      <p className={styles.explication}>
        Tapez un de vos codes de récupération, puis créez une nouvelle passkey. Le code ne pourra plus servir, et vos
        autres appareils seront déconnectés.
      </p>
      <label className={styles.etiquette} htmlFor="code">Code de récupération</label>
      {/* Sans correction : certains navigateurs envoient le texte à un service en ligne pour le vérifier */}
      <input id="code" className={styles.code} value={saisie} onChange={(e) => setSaisie(e.target.value)} disabled={enCours !== undefined}
        placeholder="XXXXX-XXXXX-XXXXX-XXXXX-XXXXX" autoComplete="off" autoCapitalize="characters" autoCorrect="off" spellCheck={false}
        aria-invalid={incomplet} aria-describedby="erreur" autoFocus />
      <div className={styles.actions}>
        <Bouton type="submit" disabled={enCours !== undefined}>{enCours ? 'En attente de votre appareil…' : 'Créer une passkey'}</Bouton>
        {enCours && <Bouton discret onClick={annuler}>Annuler</Bouton>}
      </div>
      <p id="erreur" role="alert" className={styles.erreur}>
        {incomplet ? 'Ce code n\'est pas complet : il compte 25 lettres et chiffres.' : erreur}
      </p>
      {!enCours && <a className={styles.lien} href="#">Retour</a>}
    </form>
  )
}
