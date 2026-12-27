# Sécurité

Contrôle fait en décembre 2026, avant d'accueillir des testeurs (ticket #25). À refaire avant une ouverture au public (#32).
L'appel de phares et le klaxon (#27) ont été contrôlés à leur ajout.

**Résultat : aucun problème grave n'est resté ouvert dans le code.** Personne n'a réussi à lire ou à modifier le compte d'un
autre, ni à voler un accès My Renault. En cas de doute sur un vol : [incident.md](incident.md).

## Une preuve par exigence

| Exigence | Preuve |
|---|---|
| ENF-01 : chacun ses données | `tests/test_securite.py` appelle **toutes** les adresses de l'API : avec le compte d'un autre, sans compte et depuis un autre site. Une adresse ajoutée sans y être décrite fait échouer les tests. |
| ENF-02 : jamais le mot de passe, jetons chiffrés | `tests/test_connexion.py`, `tests/test_coffre.py` |
| ENF-03 : jetons hors du navigateur, des journaux et du dépôt | `test_secrets_absents_du_journal`, `test_erreur_avec_l_adresse_complete_jamais_journalisee` ; recherche dans tout l'historique Git et dans chaque couche de l'image Docker : rien trouvé |
| ENF-04 : accès limité à l'usage | Relecture : Rétro lit les données et n'envoie que deux commandes. Le faux Renault des tests refuse toute autre écriture. Renault ne permet pas de demander un accès réduit : **le jeton enregistré permettrait d'envoyer aussi les autres commandes.** |
| ENF-05 : aucun relais vers Renault | La liste complète des adresses est dans `tests/test_securite.py` ; aucune ne transmet une demande libre. Seuls « phares » et « klaxon » sont acceptés : `test_commande_inconnue_refusee` |
| ENF-06 : commandes limitées en fréquence | `tests/test_commandes.py` : une par minute et par voiture, vérifiée par le serveur, même avec huit demandes simultanées ou deux comptes ; jamais renvoyée après une erreur ou un arrêt, abandonnée si elle n'est pas partie en 15 secondes. Une exception dans les limites connues. |
| ENF-07 : HTTPS, base non exposée | `test_echanges_avec_renault_en_https` et `test_en_tetes_sur_toutes_les_reponses` ; seul le port du site est ouvert, et sur cet ordinateur seulement (`compose.yaml`). Le HTTPS du site se vérifie sur le serveur (#26). |
| ENF-08 : passkeys et codes | `tests/test_acces.py`, `tests/test_recuperation.py`, `test_un_robot_n_empeche_pas_les_autres_de_se_connecter` |
| ENF-09 : positions illisibles | `tests/test_positions.py` |

À chaque pull request et chaque semaine, GitHub cherche les failles connues dans les dépendances
(`.github/workflows/dependances.yml`). Il cherche aussi les secrets envoyés par erreur.

## Ce qui reste sur l'appareil

Rétro installé comme une application est le même site, avec les mêmes protections (#64).

- **Aucun relevé, aucun trajet, aucune zone de carte.** Le serveur interdit de les garder (`no-store`), et le programme qui marche
  sans réseau (`site/public/sw.js`) ne garde que la page « Rétro ne répond pas », son style et le logo : `site/public.test.ts`.
  C'est pourquoi les trajets ne se lisent pas sans réseau.
- **La clé des positions**, jusqu'à la déconnexion. Le site peut l'utiliser, pas la copier.
- Se déconnecter ou supprimer son compte demande au navigateur de tout effacer (`Clear-Site-Data`), en plus de ce que le site efface
  lui-même : `test_deconnexion_efface_ce_que_le_navigateur_garde`.
- Un visiteur sans compte ne reçoit que le logo, les icônes et des captures aux données inventées :
  `test_un_visiteur_peut_installer_l_application`.

## Ce que le contrôle a fait changer

- Un robot pouvait remplir le disque en créant des comptes avec des passkeys énormes : leur taille, leur nombre et les
  demandes de chaque visiteur sont limités.
- Un robot pouvait empêcher les autres de se connecter, ou d'utiliser leurs codes. Les essais sont maintenant comptés par
  visiteur, à condition de régler `RETRO_PROXY` en ligne.
- Un cookie volé suffisait à arrêter les relevés : la passkey est redemandée.
- Le navigateur n'accepte plus le site en HTTP après une première visite en HTTPS.
- Changer la clé des accès efface aussi leur ancienne version des fichiers de la base.
- Changer de compte dans le même navigateur oublie le mot de passe My Renault en attente d'un code.

## Ce qu'obtient un voleur

La page de présentation (`site/src/pages/Presentation.tsx`) résume ce tableau et les limites pour les visiteurs : la corriger en
même temps.

| Il a | Il peut | Il ne peut pas |
|---|---|---|
| Une copie de la base | Lire numéros de série, modèles, images, dates, kilométrages, carburant et noms des passkeys | Lire les positions et les pleins corrigés, utiliser les accès My Renault, se connecter |
| La base et le dossier des clés | En plus, utiliser les accès My Renault : position actuelle et commandes | Lire l'historique des positions |
| Le droit de modifier la base ou le site | Remplacer les clés publiques, et lire les positions et les accès **suivants** ; voler la clé de ceux qui ouvrent un site modifié | Lire l'historique de ceux qui ne reviennent pas sur le site |
| Un cookie de connexion | Voir ce que voit l'utilisateur, positions exclues, 30 jours au plus ; changer le carburant choisi, remplacer ou effacer ses pleins corrigés ; déclencher les phares ou le klaxon, une fois par minute | Changer les passkeys, les codes, les voitures suivies ou supprimer le compte |
| Un code de récupération | Ouvrir le compte et ses positions | Rester discret : le code est barré et les autres appareils sont déconnectés |

## Limites connues

- **Tout le monde peut s'inscrire.** L'invitation est prévue avant la mise en ligne (#26).
- Rétro accepte 20 essais de connexion à My Renault par heure pour l'ensemble des comptes, afin que Renault ne bloque pas son
  adresse. Plusieurs comptes malveillants peuvent les épuiser ; l'invitation les écarte.
- Rétro ne coupe pas les connexions trop lentes : le serveur web placé devant doit le faire (#26).
- Après une récupération, les anciennes passkeys restent valables tant que l'utilisateur ne les a pas écartées. Rétro ne peut pas
  savoir laquelle est perdue : il le demande, sur toutes les pages du compte, jusqu'à la réponse.
- Un voleur qui a un code de récupération, ou qui sait déverrouiller l'appareil volé, peut répondre à cette question à la place du
  propriétaire, et supprimer ses passkeys. Répondre vite, puis remplacer ses codes. La date du dernier code utilisé, elle, ne
  s'efface pas.
- Une déconnexion cache aussitôt les trajets dans les autres onglets du même navigateur. Si la session est fermée d'ailleurs, par
  exemple par une récupération sur un autre appareil, ils restent affichés jusqu'à une minute.
- Rétro installé ne redemande pas la passkey à chaque ouverture : pendant 30 jours, une personne qui tient le téléphone déverrouillé
  voit les trajets. Un code de récupération utilisé ailleurs la déconnecte aussitôt ; il
  faut ensuite supprimer la passkey perdue. Sur iPhone, l'application a sa propre session :
  se déconnecter dans Safari ne la déconnecte pas.
- La passkey est redemandée avant de télécharger ses données, mais par le site, pas par le serveur : il donne déjà les mêmes relevés
  à la page de la voiture. Avec un cookie volé, les positions restent illisibles. Une personne devant un ordinateur laissé ouvert
  voit déjà les trajets à l'écran.
- La passkey n'est pas redemandée avant une commande : devant sa voiture, ce serait trop long. Une confirmation suffit, car ni
  les phares ni le klaxon n'ouvrent la voiture ou ne disent où elle est. En ajouter une autre demanderait de revoir ce choix.
- La limite d'une commande par minute se fie aux commandes enregistrées. Si deux personnes ont accès à la même voiture et que l'une
  supprime son compte juste après une commande, l'autre peut en envoyer une sans attendre la fin de la minute. Il faut une passkey
  et un accès à la voiture, qui permet déjà la même chose dans l'application My Renault.
- Deux personnes qui ont accès à la même voiture dans Rétro voient chacune que l'autre vient d'envoyer une commande : c'est la
  même attente pour les deux. Un ancien propriétaire ne le voit plus dès que Rétro a relu la liste de ses voitures, une fois par
  jour.
- Si plusieurs comptes Rétro suivent la même voiture, ils la relèvent à tour de rôle : à deux, chacun reçoit un relevé toutes les
  10 minutes au lieu de 5. Le relevé de l'un n'est pas copié chez l'autre, car un ancien propriétaire pourrait voir les trajets du
  nouveau. Une personne qui a accès à la voiture peut donc ralentir les relevés des autres en créant des comptes ; l'invitation (#26)
  l'écarte. Un compte en pause laisse sa place, mais chacun de ses essais compte pour un tour, même raté. La liste des voitures, lue
  une fois par jour, l'est encore pour chaque compte.

## Ce qui n'a pas été vérifié

- Le comportement du vrai Renault : seuils de blocage, fermeture des sessions sur tous les appareils.
- Un vrai serveur, avec son nom de domaine et son certificat (#26).
- L'installation et les passkeys sur un vrai iPhone et un vrai téléphone Android : il faut l'adresse en HTTPS (#26).
- Un contrôle par une personne extérieure au projet : à prévoir avant l'ouverture au public (#32).
