import { useRef } from 'react'
import { Bouton } from '../composants/Bouton'
import { Ciel } from '../composants/Ciel'
import { Marque } from '../composants/Marque'
import { Carte } from '../composants/presentation/Carte'
import { Coffre } from '../composants/presentation/Coffre'
import { Distances, Plein, Reperer } from '../composants/presentation/Demos'
import { Route } from '../composants/presentation/Route'
import { seConnecter } from '../donnees/acces'
import { installee } from '../donnees/installation'
import { useDemande } from '../donnees/useDemande'
import styles from './Presentation.module.css'

/**
 * Première page d'un visiteur : ce que fait Rétro, et ce qui protège ses données.
 * Tout ce qui est dit de la sécurité doit rester vrai : à relire avec docs/securite.md et Donnees.tsx.
 */
export function Presentation({ connecte, onFini }: { connecte: boolean; onFini: () => void }) {
  const { enCours, erreur, lancer, annuler } = useDemande()
  const securite = useRef<HTMLHeadingElement>(null)

  async function connecter() {
    // Ouvre la voiture, même depuis #presentation
    if (await lancer('connexion', seConnecter)) location.hash = ''
    onFini()
  }
  // L'adresse après « # » choisit la page : un lien vers cette section la quitterait
  function voirSecurite() {
    securite.current?.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
    securite.current?.focus({ preventScroll: true })
  }
  const inscription = connecte
    ? <a className={styles.principal} href="#">Ouvrir Rétro</a>
    : <a className={styles.principal} href="#inscription">Créer mon compte</a>

  return (
    <main className={styles.page}>
      <section className={styles.heros}>
        <Ciel />
        <header className={styles.entete}>
          <Marque />
          {!connecte && (
            <div className={styles.connexion}>
              {enCours && <Bouton discret onClick={annuler}>Annuler</Bouton>}
              <Bouton discret disabled={enCours !== undefined} onClick={() => void connecter()}>{enCours ? 'En attente…' : 'Se connecter'}</Bouton>
            </div>
          )}
        </header>
        <p role="alert" className={styles.erreur}>{erreur}</p>
        <div className={styles.accroche}>
          <h1>Les trajets de votre Renault, sous votre clé</h1>
          <p>
            Rétro suit votre voiture connectée et reconstitue ses déplacements. Les lieux enregistrés sont chiffrés avec une
            clé que vous seul pouvez utiliser.
          </p>
          <div className={styles.actions}>
            {inscription}
            <Bouton discret onClick={voirSecurite}>Comment c'est protégé</Bouton>
          </div>
          {!connecte && <a className={styles.perdue} href="#recuperation">J'ai perdu ma passkey</a>}
        </div>
        <Route />
      </section>

      <section className={styles.section}>
        <div className={styles.intro}>
          <h2 className={styles.titre}>Vous conduisez, Rétro note</h2>
          <p>Toutes les 5 minutes, il demande à Renault où est la voiture et ce que dit son compteur. Il en déduit vos trajets. Les exemples de cette page sont inventés.</p>
        </div>
        <Carte />
        <div className={styles.demos}>
          <Distances />
          <div className={styles.colonne}><Plein /><Reperer /></div>
        </div>
      </section>

      <section className={styles.nuit}>
        <div className={styles.section}>
          <div className={styles.intro}>
            <h2 ref={securite} tabIndex={-1} className={styles.titre}>Sans vous, les lieux enregistrés sont illisibles</h2>
            <p>Quelques positions suffisent pour savoir où l'on habite et où l'on travaille. Voici ce qui arrive à chacune.</p>
          </div>
          <Coffre />
          <dl className={styles.garanties}>
            <div>
              <dt>Aucun mot de passe à créer</dt>
              <dd>Vous entrez avec une passkey : votre empreinte, votre visage ou le code de l'appareil. Elle ne marche que sur le vrai site, donc un faux ne peut pas vous la voler.</dd>
            </div>
            <div>
              <dt>Celui de My Renault n'est jamais enregistré</dt>
              <dd>Il sert à demander un accès à Renault. Rétro garde cet accès chiffré, et vous pouvez le retirer quand vous voulez.</dd>
            </div>
            <div>
              <dt>Aucun pisteur</dt>
              <dd>Ni publicité, ni traceur. Même la carte vient de Rétro : aucun autre site ne sait ce que vous consultez.</dd>
            </div>
            <div>
              <dt>Vous partez quand vous voulez</dt>
              <dd>Les trajets s'effacent au bout de 12 mois, ou de la durée que vous choisissez. Vous pouvez les télécharger et supprimer votre compte vous-même.</dd>
            </div>
          </dl>
        </div>
      </section>

      <section className={styles.section}>
        <div className={styles.intro}>
          <h2 className={styles.titre}>Ce que Rétro voit quand même</h2>
          <p>Les lieux sont protégés, pas tout le reste. Voici ce que peut lire la personne qui gère Rétro.</p>
        </div>
        <div className={styles.defile} tabIndex={0} role="region" aria-label="Ce que peut lire la personne qui gère Rétro">
          <table className={styles.tableau}>
            <thead><tr><th scope="col">Donnée</th><th scope="col">Lisible par cette personne ?</th></tr></thead>
            <tbody>
              <Ligne quoi="Lieux enregistrés : départs, arrivées, stations corrigées" reponse="Non, sauf si elle modifie Rétro" protege />
              <Ligne quoi="Heures et distances des trajets, kilométrage, carburant" reponse="Oui" />
              <Ligne quoi="Voiture et numéro de série, noms des passkeys, commandes envoyées" reponse="Oui" />
              <Ligne quoi="Dernière position de la voiture" reponse="Oui, avec votre accès à My Renault, qui permet aussi les commandes" />
              <Ligne quoi="Zones de carte que vous regardez" reponse="Au passage, sans être enregistrées" />
            </tbody>
          </table>
        </div>
        <a className={styles.suite} href="#donnees">Tout ce que Rétro garde, et combien de temps</a>
        <details className={styles.technique}>
          <summary>Le détail technique, pour les curieux</summary>
          <dl>
            <dt>Positions</dt>
            <dd>Chiffrement HPKE (RFC 9180), avec la courbe P-256 et AES-256-GCM. Votre navigateur crée la paire de clés ; Rétro n'a que la clé publique, et des copies de la clé privée que seuls vos passkeys et vos codes de récupération ouvrent.</dd>
            <dt>Passkeys</dt>
            <dd>Standard WebAuthn. Rétro n'enregistre que leur partie publique. L'extension PRF donne à votre navigateur le secret qui ouvre vos positions ; il n'est jamais envoyé. Si votre passkey ne sait pas le faire, Rétro vous propose d'en ajouter une autre.</dd>
            <dt>Accès à My Renault</dt>
            <dd>Chiffré avec une clé rangée hors de la base de données. Votre navigateur ne le reçoit jamais.</dd>
            <dt>Limites</dt>
            <dd>Rétro lit chaque position avant de la chiffrer. Il garde la dernière en mémoire, sans l'écrire, tant que la voiture est suivie. Une personne qui modifierait la base pourrait lire les positions suivantes. Si elle modifiait le site, elle pourrait aussi voler votre clé à votre prochaine visite, donc lire les anciennes. Personne d'extérieur au projet n'a encore contrôlé le code.</dd>
            <dt>Si vous perdez tout</dt>
            <dd>Sans passkey ni code de récupération, l'historique est perdu : personne ne peut le rouvrir pour vous.</dd>
          </dl>
        </details>
      </section>

      <section className={styles.fin}>
        <div className={styles.section}>
          <h2 className={styles.titre}>Trois étapes, puis vous roulez</h2>
          <ol className={styles.etapes}>
            <li><h3>Créez une passkey</h3><p>Avec votre empreinte ou votre visage. Rétro ne demande pas d'adresse e-mail.</p></li>
            <li><h3>Connectez My Renault</h3><p>Il faut une voiture déjà ajoutée dans l'application, avec ses services connectés.</p></li>
            <li><h3>Prenez la route</h3><p>Votre premier trajet apparaît peu après l'arrivée.</p></li>
          </ol>
          <div className={styles.actions}>{inscription}</div>
          <footer className={styles.pied}>
            <p>Projet personnel et gratuit, en essai, sans lien avec Renault.</p>
            {!installee() && <a href="#installer">Installer l'application</a>}
            <a href="#donnees">Vos données et mentions légales</a>
          </footer>
        </div>
      </section>
    </main>
  )
}

function Ligne({ quoi, reponse, protege }: { quoi: string; reponse: string; protege?: boolean }) {
  return <tr><th scope="row">{quoi}</th><td className={protege ? styles.protege : undefined}>{reponse}</td></tr>
}
