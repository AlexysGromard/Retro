import { useRef } from 'react'
import { Bouton } from '../composants/Bouton'
import { Ciel } from '../composants/Ciel'
import { Carte } from '../composants/presentation/Carte'
import { Coffre } from '../composants/presentation/Coffre'
import { Distances, Plein, Reperer } from '../composants/presentation/Demos'
import { Route } from '../composants/presentation/Route'
import { demanderPasskey } from '../donnees/acces'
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
    await lancer('connexion', (annulation) => demanderPasskey('connexion', annulation))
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
          <p className={styles.marque}>Rétro</p>
          {!connecte && (enCours
            ? <Bouton discret onClick={annuler}>Annuler</Bouton>
            : <Bouton discret onClick={() => void connecter()}>Se connecter</Bouton>)}
        </header>
        <p role="alert" className={styles.erreur}>{erreur}{erreur && <> <a href="#recuperation">J'ai perdu ma passkey</a></>}</p>
        <div className={styles.accroche}>
          <h1>Les trajets de votre Renault, lisibles par vous seul</h1>
          <p>
            Rétro suit votre voiture connectée et reconstitue ses déplacements. L'historique des lieux est chiffré avec une clé
            que vous seul pouvez utiliser.
          </p>
          <div className={styles.actions}>
            {inscription}
            <Bouton discret onClick={voirSecurite}>Comment c'est protégé</Bouton>
          </div>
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
            <h2 ref={securite} tabIndex={-1} className={styles.titre}>Même Rétro ne peut pas relire où vous êtes allé</h2>
            <p>Des trajets disent où l'on habite, où l'on travaille et quand la maison est vide. Voici ce qui arrive à chaque position.</p>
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
              <dd>Ni publicité, ni mesure d'audience. Même la carte vient de Rétro : aucun autre site ne sait ce que vous consultez.</dd>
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
          <p>Aucun service ne protège de tout. Autant le savoir avant de lui confier sa voiture.</p>
        </div>
        <div className={styles.defile} tabIndex={0} role="region" aria-label="Qui a accès à quoi">
          <table className={styles.tableau}>
            <thead><tr><td /><th scope="col">Vous</th><th scope="col">La personne qui gère Rétro</th></tr></thead>
            <tbody>
              <Ligne quoi="Historique des lieux et des trajets" elle="Non" protege />
              <Ligne quoi="Corrections de vos pleins" elle="Non" protege />
              <Ligne quoi="Kilométrage, dates, carburant, modèle" elle="Oui" />
              <Ligne quoi="Position en ce moment, phares et klaxon" elle="Possible, avec votre accès à My Renault" />
            </tbody>
          </table>
        </div>
        <details className={styles.technique}>
          <summary>Le détail technique, pour les curieux</summary>
          <dl>
            <dt>Positions</dt>
            <dd>Chiffrement HPKE (RFC 9180), avec la courbe P-256 et AES-256-GCM. Votre navigateur crée la paire de clés ; Rétro n'a que la clé publique, et des copies de la clé privée que seuls vos passkeys et vos codes de récupération ouvrent.</dd>
            <dt>Passkeys</dt>
            <dd>Standard WebAuthn. Rétro n'enregistre que leur partie publique. L'extension PRF donne à votre navigateur le secret qui ouvre vos positions ; il n'est jamais envoyé. Si votre passkey ne sait pas le faire, Rétro vous propose d'en ajouter une autre.</dd>
            <dt>Accès à My Renault</dt>
            <dd>Chiffré avec une clé rangée hors de la base de données. Seul le programme qui fait les relevés peut l'ouvrir, et votre navigateur ne le reçoit jamais.</dd>
            <dt>Limites</dt>
            <dd>Rétro voit chaque position un instant, avant de la chiffrer. Un pirate qui modifierait le site pourrait piéger votre visite suivante. Et personne d'extérieur au projet n'a encore contrôlé le code.</dd>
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
            <a href="#donnees">Vos données et mentions légales</a>
          </footer>
        </div>
      </section>
    </main>
  )
}

function Ligne({ quoi, elle, protege }: { quoi: string; elle: string; protege?: boolean }) {
  return <tr><th scope="row">{quoi}</th><td>Oui</td><td className={protege ? styles.protege : undefined}>{elle}</td></tr>
}
