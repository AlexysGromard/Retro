import { Panneau } from '../composants/Panneau'
import { DUREES, enMois } from '../donnees/acces'
import { lireMentions } from '../donnees/mentions'
import { useActualisation } from '../donnees/useActualisation'
import styles from './Compte.module.css'

/**
 * Ce que Rétro garde, pourquoi, combien de temps et sous la responsabilité de qui (ENF-34). Lisible sans compte.
 * À modifier avec docs/donnees-personnelles.md dès que Rétro garde autre chose.
 */
export function Donnees() {
  const { donnees: mentions, erreur } = useActualisation('mentions', lireMentions)
  const reglage = (valeur: string | undefined) => valeur || (mentions ? 'Pas encore indiqué' : erreur ? 'Rétro ne répond pas' : 'Chargement…')
  const contact = mentions?.contact ? <a href={`mailto:${mentions.contact}`}>{mentions.contact}</a> : reglage(undefined)
  return (
    <main className={styles.page}>
      <a className={styles.retour} href="#">← Retour</a>
      <h1 className={styles.titre}>Vos données et mentions légales</h1>
      <p className={styles.doux}>
        Les trajets d'une voiture montrent où l'on habite, où l'on travaille et ses habitudes. Voici ce que Rétro en fait.
      </p>

      <Panneau titre="L'essentiel">
        <ul className={styles.explications}>
          <li>Rétro garde vos trajets pour vous les montrer, et rien d'autre : pas de publicité, pas de revente, pas de traceur.</li>
          <li>Ils sont effacés au bout de {enMois(12)}. Vous pouvez choisir de {enMois(DUREES[0])} à {enMois(DUREES[DUREES.length - 1])} dans «&nbsp;Mon compte&nbsp;».</li>
          <li>Les positions enregistrées sont chiffrées : seuls vos passkeys et vos codes de récupération les ouvrent.</li>
          <li>Si d'autres personnes conduisent votre voiture, <strong>prévenez-les</strong> : leurs trajets sont enregistrés aussi.</li>
          <li>Vous pouvez tout arrêter ou tout effacer vous-même, à tout moment.</li>
        </ul>
      </Panneau>

      <Panneau titre="Ce que Rétro garde, et combien de temps">
        <dl className={styles.definitions}>
          <dt>Positions, dates des trajets, carburant et autonomie</dt>
          <dd>Pendant la durée choisie, puis effacés automatiquement. Une voiture garée garde sa dernière position tant que Renault la transmet.</dd>
          <dt>Dernière position reçue</dt>
          <dd>
            Lisible par Rétro, mais seulement en mémoire, pour savoir si la voiture a bougé. Elle est oubliée quand vous arrêtez
            de suivre la voiture, déconnectez My Renault ou supprimez votre compte, et à chaque redémarrage.
          </dd>
          <dt>Pleins de carburant</dt>
          <dd>
            Pendant la même durée. Votre navigateur les estime et cherche lui-même la station : Rétro ne sait pas laquelle. Ce que
            vous corrigez est chiffré comme vos positions.
          </dd>
          <dt>Appels de phares et klaxon</dt>
          <dd>La date et le résultat de chaque commande, pendant la même durée.</dd>
          <dt>Kilométrage</dt>
          <dd>Jusqu'à la suppression de votre compte. Après la durée choisie, il n'en reste qu'un par jour, sans heure, pour le graphique.</dd>
          <dt>Voitures : numéro de série, modèle, énergie, carburant choisi et image</dt>
          <dd>Jusqu'à la suppression de votre compte.</dd>
          <dt>Accès à My Renault</dt>
          <dd>
            Chiffré, jusqu'à ce que vous le déconnectiez. Si vous demandez à Renault de fermer vos sessions, environ 24 heures
            de plus si Renault ne répond pas. Votre mot de passe n'est jamais enregistré ; votre adresse e-mail non plus, sauf une
            empreinte chiffrée avec l'accès, qui sert à reconnaître le même compte.
          </dd>
          <dt>Compte Rétro</dt>
          <dd>
            Un identifiant tiré au hasard, la partie publique de vos passkeys, leur nom, les dates de vos connexions, une
            empreinte de vos codes et la date du dernier utilisé, jusqu'à la suppression du compte. La clé de vos positions y est aussi, fermée : seuls vos
            passkeys et vos codes l'ouvrent.
          </dd>
          <dt>Adresse IP</dt>
          <dd>Jamais enregistrée. Elle reste moins d'une demi-heure en mémoire après une connexion ou un code de récupération faux, pour freiner les robots.</dd>
          <dt>Zones de carte que vous regardez</dt>
          <dd>Jamais enregistrées. Rétro les voit passer, car c'est lui qui fournit la carte.</dd>
          <dt>Dans votre navigateur</dt>
          <dd>
            Un cookie de connexion, 30 jours au plus, un autre pendant l'usage d'une passkey, et la clé de vos positions jusqu'à
            votre déconnexion. Ils sont indispensables au site ; aucun ne sert à vous suivre. S'y ajoute une page à montrer sans
            réseau, qui ne contient rien sur vous : vos trajets ne sont jamais gardés sur l'appareil.
          </dd>
        </dl>
      </Panneau>

      <Panneau titre="Pourquoi, et qui les voit">
        <p>
          Tout vient de votre compte My Renault, que vous choisissez de connecter. Rétro s'en sert pour le service que vous lui
          demandez : montrer où est votre voiture, ses trajets et son kilométrage. La base légale est donc l'exécution de ce
          service (article 6.1.b du RGPD). Pour les autres conducteurs, c'est l'intérêt légitime à suivre sa propre voiture
          (article 6.1.f). Rien n'est obligatoire, mais sans cet accès, Rétro n'a rien à montrer.
        </p>
        <p>
          Pour savoir si Rétro fonctionne, la personne qui l'administre peut aussi compter les comptes, ceux utilisés récemment, les
          voitures suivies et les accès à reconnecter : seulement des totaux (intérêt légitime, article 6.1.f).
        </p>
        <p>
          Vous seul pouvez relire vos positions enregistrées. Rétro voit quand même chaque position au moment où il la reçoit
          de Renault, juste avant de la chiffrer. La personne qui l'administre peut lire tout le reste de cette page : numéro de
          série, dates, kilométrage, carburant, commandes, noms des passkeys. Elle a aussi les moyens d'utiliser votre accès à My Renault, donc
          de demander à Renault où est la voiture à cet instant ou de lui envoyer des commandes : ne connectez votre compte que si vous lui faites confiance. Les données sont stockées chez l'hébergeur indiqué plus bas. Les autres comptes ne voient rien.
        </p>
      </Panneau>

      <Panneau titre="Voiture partagée">
        <p>
          Avant de suivre une voiture que d'autres conduisent, dites-leur que ses trajets sont enregistrés, combien de temps, et
          que vous les voyez. Rétro ne sait pas qui conduit. N'importe quel conducteur peut écrire à l'adresse de contact.
          Rétro ne doit pas servir à surveiller quelqu'un à son insu.
        </p>
      </Panneau>

      <Panneau titre="Vos droits">
        <ul className={styles.explications}>
          <li><strong>Effacer :</strong> réduisez la durée ou supprimez votre compte, dans «&nbsp;Mon compte&nbsp;».</li>
          <li><strong>Arrêter :</strong> décochez une voiture ou déconnectez My Renault, dans «&nbsp;Mes voitures&nbsp;».</li>
          <li>
            <strong>Récupérer :</strong> téléchargez vos relevés et vos trajets dans «&nbsp;Mon compte&nbsp;». Votre navigateur crée les
            fichiers : ils ne sont pas chiffrés, rangez-les en lieu sûr.
          </li>
          <li>
            <strong>Consulter, corriger, limiter ou vous opposer :</strong> écrivez à l'adresse de contact. Réponse sous un
            mois. Rétro ne peut pas ouvrir vos positions à votre place : vous les consultez vous-même sur le site.
          </li>
          <li>
            En cas de désaccord, vous pouvez déposer une plainte auprès de la CNIL :{' '}
            <a href="https://www.cnil.fr/fr/plaintes" target="_blank" rel="noreferrer">cnil.fr/fr/plaintes</a>.
          </li>
        </ul>
      </Panneau>

      <Panneau titre="Mentions légales">
        <dl className={styles.definitions}>
          <dt>Éditeur du site et responsable des données</dt>
          <dd>{reglage(mentions?.responsable)}</dd>
          <dt>Contact</dt>
          <dd>{contact}</dd>
          <dt>Hébergeur</dt>
          <dd>{reglage(mentions?.hebergeur)}</dd>
        </dl>
        <p className={styles.doux}>
          Rétro est un projet personnel, gratuit et indépendant. Ce n'est pas un service de Renault. «&nbsp;Renault&nbsp;» et «&nbsp;My Renault&nbsp;»
          sont ses marques, et c'est à lui qu'appartient aussi l'image des voitures.
        </p>
      </Panneau>

      <Panneau titre="Conditions d'utilisation">
        <ul className={styles.explications}>
          <li>Ne connectez que votre propre compte My Renault, et ne suivez que des voitures que vous avez le droit de suivre.</li>
          <li>Rétro est en essai : il peut s'arrêter, se tromper ou perdre des données. Il dépend de Renault, qui peut couper l'accès.</li>
          <li>Les trajets et leurs heures sont reconstitués, donc approximatifs : ils ne prouvent rien et ne remplacent pas un carnet de bord.</li>
          <li>Gardez vos codes de récupération : personne ne peut rouvrir vos positions à votre place.</li>
        </ul>
      </Panneau>
    </main>
  )
}
