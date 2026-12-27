# Rétro

Historique des trajets et du kilométrage des voitures connectées à My Renault.
Le cahier des charges est dans [docs/cahier-des-charges.md](docs/cahier-des-charges.md).

## Lancer Rétro

Toutes les commandes se lancent depuis le dossier du projet.

### 1. Démarrer

Avec Docker, version 28 ou plus récente :

```sh
docker compose up -d
```

Ou sans Docker, avec [uv](https://docs.astral.sh/uv/getting-started/installation/) et [Node.js 26](https://nodejs.org) :

```sh
(cd site && npm ci && npm run build)   # construit le site
uv run python -m retro                 # lance la collecte et le site, jusqu'à Ctrl+C
```

Le site s'ouvre sur <http://localhost:8000>, depuis cet ordinateur seulement.

Si le port 8000 est déjà pris, vérifier d'abord que Rétro n'est pas déjà lancé. Sinon, en choisir un autre :
avec Docker, écrire `RETRO_PORT=8080` dans un fichier `.env` ; sans Docker, l'ajouter devant la commande.

### 2. Créer son compte Rétro

À la première visite, choisir « Créer un compte ». L'ordinateur enregistre une passkey, qui se
déverrouille avec l'empreinte, le visage ou le code de session : il n'y a ni mot de passe ni adresse e-mail.

Une passkey enregistrée par un navigateur n'est pas toujours visible dans les autres. Pour se connecter avec
Safari et avec Chrome, l'enregistrer dans le trousseau iCloud ou dans un gestionnaire de mots de passe commun.

Une fois le compte créé, Rétro affiche 10 codes de récupération, une seule fois. Les imprimer, ou les ranger
ailleurs que sur cet ordinateur. La page « Mon compte » permet d'ajouter une seconde passkey et de remplacer
ses codes.

**Les positions sont chiffrées dès l'inscription**, sans rien à régler ni code de plus : seuls les passkeys et ces mêmes
codes de récupération les ouvrent, dans le navigateur. La personne qui héberge Rétro ne peut pas relire l'historique,
ni le retrouver si tout est perdu.

Toutes les passkeys ne savent pas ouvrir des données chiffrées : celles du trousseau iCloud (macOS 15.4 et iOS 18.4 ou
plus récents) et du gestionnaire de mots de passe de Google le savent, pas celles que Chrome enregistre dans son profil sur
Mac. Avec une passkey qui ne le sait pas, tout marche sauf les positions, et le site le dit.

Si la passkey est perdue, choisir « J'ai perdu ma passkey » et taper un code : il permet d'en enregistrer une
nouvelle, qui ouvre aussi les positions, puis ne sert plus à se connecter.

En dernier recours, sans passkey ni code, la commande ci-dessous crée un code de secours pour le compte choisi dans la
liste. **Il rouvre le compte, pas les positions** : ni les anciennes ni les suivantes. Un code
retrouvé plus tard les ouvre encore, dans « Mon compte ». Sinon, supprimer le compte et en créer un autre.

```sh
docker compose exec site python -m retro.comptes   # avec Docker
uv run python -m retro.comptes                     # sans Docker
```

Plusieurs personnes peuvent créer un compte, et chacune ne voit que ses voitures. Si une voiture change de
propriétaire, le nouveau part d'un historique vide.

**Ne pas encore mettre Rétro en ligne** : tout le monde pourrait s'y inscrire (ticket #26).

### 3. Connecter son compte My Renault

Sur le site, choisir « Connecter ma voiture », puis donner l'identifiant et le mot de passe de l'application
My Renault. Pour l'instant, seuls les comptes ouverts en France sont acceptés. Si Renault envoie un code par e-mail, le site le demande. Rétro cherche ensuite les voitures du compte :
cocher celles à suivre. Leur premier relevé arrive dans la minute, ou en 5 minutes si un autre compte Rétro suit déjà la même
voiture, et elles restent invisibles pour les autres comptes
Rétro. La page « Mes voitures » permet de changer ce choix.

Le mot de passe est transmis à Renault et n'est jamais enregistré. Rétro ne garde que l'accès reçu en échange et
une empreinte de l'identifiant My Renault, chiffrés ensemble.

Rétro accepte 5 essais de connexion par heure. Si Renault bloque le compte après trop d'erreurs, il attend 30 minutes
avant de laisser réessayer.

### 4. Dire qui répond des données

À faire avant d'inviter quelqu'un d'autre. La page « Vos données et mentions légales » affiche ces trois réglages. Avec
Docker, les écrire dans le fichier `.env`, qui n'est pas envoyé sur GitHub ; sans Docker, les ajouter devant la commande.

```sh
RETRO_RESPONSABLE="Prénom Nom"
RETRO_CONTACT="adresse créée pour Rétro"
RETRO_HEBERGEUR="Nom, adresse et téléphone de l'hébergeur"
```

Ces informations sont visibles par toute personne qui ouvre le site, même sans compte. Ce que Rétro garde, pourquoi et
combien de temps est décrit dans [docs/donnees-personnelles.md](docs/donnees-personnelles.md).

### 5. Télécharger le fond de carte

Une seule fois, avec `pmtiles` (`brew install pmtiles`, ou [un autre système](https://docs.protomaps.com/pmtiles/cli)),
pour la zone où roule la voiture. Recharger ensuite la page.

```sh
outils/carte.sh 3.6,44.1,7.2,46.5     # une zone : ouest,sud,est,nord en degrés
outils/carte.sh france                # toute la France métropolitaine (plusieurs Go)
```

Le fournisseur du fond de carte voit la zone demandée : mieux vaut une région entière que les
alentours de son domicile. Le navigateur, lui, ne contacte aucun service tiers.

## Au quotidien

| | Avec Docker | Sans Docker |
|---|---|---|
| Arrêter | `docker compose down` | Ctrl+C |
| Relancer | `docker compose up -d` | `uv run python -m retro` |
| Mettre à jour, après `git pull` | `docker compose up -d --build` | reconstruire le site, puis relancer |
| Lire les messages | `docker compose logs` | dans le terminal |
| Compter les comptes et les voitures suivies | `docker compose exec site python -m retro.statistiques` | `uv run python -m retro.statistiques` |

- Rétro relève le kilométrage, la position, le carburant et l'autonomie toutes les 5 minutes
  (`RETRO_INTERVALLE`, en secondes : 300 au minimum. Au-delà de 1500, les stations des pleins ne sont plus reconnues).
- Si plusieurs comptes Rétro suivent la même voiture, ils la relèvent à tour de rôle : ce délai est multiplié par leur nombre, et
  la limite de 1500 vaut pour le total. Renault n'est ainsi pas plus sollicité que pour un seul.
- Il n'envoie à la voiture que l'appel de phares et le klaxon, quand on les demande sur le site : une seule commande par minute,
  jamais renvoyée après une erreur. Le site ne montre pas celles que la voiture n'accepte pas. Une commande qui n'est
  pas partie en 15 secondes est abandonnée.
- Il télécharge aussi l'image de la voiture, si My Renault en donne une, et la garde dans sa base. Sinon, le site montre
  une silhouette. Cette image appartient à Renault : ne pas la publier.
- La voiture de la page de présentation est `site/prive/voiture.webp`, lue à la construction du site. C'est aussi une image de
  Renault, donc Git l'ignore : sans ce fichier, la page montre une silhouette. L'image attendue fait 678 × 289, sur fond
  transparent, avec la voiture de profil, tournée vers la droite et posée sur le bord du bas.
- Si une voiture transmet son carburant, Rétro télécharge les
  [prix officiels des carburants](https://www.prix-carburants.gouv.fr/rubrique/opendata/) de toute la France : 7 Mo la
  première fois, avec les 29 derniers jours, puis environ 90 Mo par an gardés dans le dossier `prix`, à côté de la base. Le site
  s'en sert pour estimer le prix de chaque plein. Choisir d'abord le carburant de la voiture, dans le bloc « Carburant ».
- **Rien n'est relevé quand l'ordinateur est éteint ou en veille.** Les trajets faits pendant ce temps
  sont regroupés en un seul, avec des heures approximatives.
- Si Rétro signale que les relevés sont arrêtés, choisir « Me reconnecter à My Renault » : ils reprennent dans la
  minute, avec les mêmes voitures et le même historique.
- Les positions et les trajets sont effacés au bout de 12 mois ; il reste ensuite un kilométrage par jour. Chacun change
  cette durée dans « Mon compte ». La réduire efface tout de suite ce qui dépasse, sans retour possible.
- « Télécharger mes données », dans « Mon compte », donne les relevés et les trajets en CSV, pour un tableur, ou en JSON. Ces
  fichiers contiennent les positions et ne sont pas chiffrés. Un relevé allégé au bout de la durée choisie y est noté à midi (UTC).
- Sans clé pour les protéger, les positions ne sont pas enregistrées : le site affiche alors « Protéger mes positions ».
- Les relevés faits avec Docker et sans Docker sont séparés : mieux vaut garder la même façon de lancer Rétro.

### Après la mise à jour qui chiffre les positions

Ouvrir le site aussitôt : aucune position n'est enregistrée avant la fin de l'étape 1.

1. Choisir « Protéger mes positions ». Les positions déjà relevées sont chiffrées, puis leur version lisible est effacée
   de la base.
2. Dans « Mon compte », remplacer les codes de récupération : les anciens n'ouvrent pas les positions.
3. Confirmer avec chacune de ses autres passkeys, sur leur appareil.

Les sauvegardes faites avant, par exemple par Time Machine, gardent les positions lisibles jusqu'à leur suppression.

## Partir, ou tout effacer

Avant d'agir, le site dit ce qui sera perdu et redemande la passkey.

- **Déconnecter My Renault**, dans « Mes voitures » : les relevés s'arrêtent et l'accès enregistré est effacé.
  L'historique reste consultable, et se reconnecter plus tard le reprend.
- **Supprimer son compte**, dans « Mon compte » : relevés, trajets, passkeys, codes et accès sont effacés aussitôt, sans
  retour possible. Le compte My Renault, lui, n'est pas supprimé.

Dans les deux cas, Rétro propose de demander à Renault de fermer les sessions du compte, y compris celles de
l'application My Renault et celles d'autres comptes Rétro reliés au même compte. Si Renault ne répond pas, Rétro réessaie
pendant 24 heures, et garde l'accès chiffré jusque-là pour pouvoir le faire ; s'il est éteint, il reprend en se
rallumant. Se reconnecter entre-temps au même compte My Renault annule la demande. Sans elle, l'accès est effacé aussitôt.

Rétro ne fait pas encore de sauvegarde. Si l'ordinateur est sauvegardé, par exemple avec Time Machine, les données
effacées restent dans les anciennes sauvegardes jusqu'à leur suppression.

## Protéger l'accès à sa voiture

Le jeton My Renault donne accès à la position de la voiture et à ses commandes. Rétro l'enregistre chiffré dans sa base.
La clé qui le relit est rangée à part, dans `~/.config/retro/cles`, ou dans le volume `cles` avec Docker. Avec Docker,
le site n'a pas cette clé : seule la collecte peut relire les accès.

- **Ne pas sauvegarder la clé avec le reste** : ensemble, ils ouvrent l'accès. Sur Mac, Rétro retire lui-même la clé
  des sauvegardes de Time Machine ; avec un autre outil, exclure ce dossier. Une clé perdue n'est pas grave :
  l'historique reste consultable, et il suffit de se reconnecter à My Renault sur le site.
- **Chiffrer le disque de l'ordinateur** (FileVault sur Mac) : une copie du disque entier contient aussi la clé.
- **Changer de clé**, sans reconnecter les comptes ni arrêter Rétro :

```sh
docker compose exec collecteur python -m retro.cle   # avec Docker
uv run python -m retro.cle                           # sans Docker
```

### Si l'accès vient d'une version précédente

Avant la connexion sur le site, Rétro gardait un seul accès, dans un fichier à part. Il ne sert plus : se connecter une
fois sur le site, l'historique est gardé. Supprimer ensuite l'ancien accès :

- sans Docker, le dossier `secrets` du projet et, dans `~/.config/retro/cles`, les fichiers au nom de 16 caractères ;
- avec Docker, le volume `retro_secrets` : `docker volume rm retro_secrets`.

### Derrière un serveur web

En ligne, Rétro est placé derrière un serveur web qui s'occupe du HTTPS. Régler alors `RETRO_ORIGINE`, l'adresse du site,
et `RETRO_PROXY`, l'adresse IP de ce serveur web **telle que Rétro la voit** : avec Docker, souvent celle de la passerelle du
réseau, donnée par `docker network inspect retro_default`. Sans ce réglage, les essais de tous les visiteurs sont comptés
ensemble, et un seul robot peut bloquer les autres. Le serveur web doit écrire lui-même l'en-tête `X-Forwarded-For`.

### Si un accès est volé

Si plusieurs comptes ou le serveur sont touchés, suivre plutôt [docs/incident.md](docs/incident.md), qui commence par tout
couper. Pour un seul compte :

Changer de clé ne suffit pas : le voleur a peut-être déjà lu le jeton.

Même chose si le dossier `secrets` d'une version précédente a été copié ou sauvegardé avant d'être chiffré.

1. Fermer toutes les sessions du compte My Renault, celle du voleur comprise :

   ```sh
   docker compose exec collecteur python -m retro.deconnexion   # avec Docker
   uv run python -m retro.deconnexion                           # sans Docker
   ```

   Si la commande échoue, ou si le mot de passe a pu être volé lui aussi, choisir « Mot de passe oublié » sur le site
   ou l'application My Renault et en enregistrer un nouveau.
2. Changer la clé de Rétro, avec la commande plus haut.
3. Se reconnecter dans l'application My Renault, puis sur le site de Rétro.

D'après SAP, qui gère ces comptes pour Renault, ces deux moyens ferment les sessions sur tous les appareils. **Cela n'a
pas été vérifié avec un vrai compte.** `uv run python -m outils.test_annulation` permet de le faire. Un accès que le
voleur venait d'ouvrir peut encore marcher un moment, dont on ne connaît pas la limite.

## Installer Rétro comme une application

Le lien « Installer l'application », en bas du site, explique comment faire sur iPhone, Android et ordinateur. **Sur un téléphone, il
faut d'abord que Rétro soit en ligne, avec une adresse en HTTPS** ([#26](https://github.com/AlexysGromard/Retro/issues/26)). En
attendant, cela marche sur cet ordinateur.

Sans réseau, l'application le dit et ne montre aucun trajet : rien n'est gardé sur l'appareil.

Le logo est `site/public/logo.svg` ; les icônes en sont tirées. Un fichier ajouté dans `site/public` n'est visible sans compte que
s'il figure dans `FICHIERS_PUBLICS` (`retro/acces.py`).

## Ce que le chiffrement des positions ne couvre pas

- Rétro voit chaque position au moment où il la relève, et garde un accès à My Renault, qui donne la dernière.
- Les dates, le kilométrage, le carburant, le numéro de série, le modèle et le nom des passkeys restent lisibles dans la base.
- Quelqu'un qui peut modifier la base peut y mettre sa propre clé, et lire les positions suivantes, pas les anciennes.
- Le site est servi par Rétro : s'il était modifié par un pirate, il pourrait voler la clé quand on ouvre ses positions.
- Le serveur fournit le fond de carte : il voit passer les zones affichées, sans les enregistrer.
- La clé ne se change pas. Si un code ou une passkey a été volé avec une copie de la base, l'historique est lisible.
- Le navigateur garde la clé jusqu'à la déconnexion : se déconnecter sur un ordinateur partagé.
- Un autre programme servi sur `localhost` pourrait demander la même passkey : n'y confirmer que Rétro.

Ce qui a été contrôlé, avec les preuves et les limites connues : [docs/securite.md](docs/securite.md).

## Développer

### Essayer sans voiture

`retro.api` lance le site sans la collecte, ici avec des données inventées, autour de Lyon :

```sh
outils/carte.sh exemple
uv run python -m outils.exemple
RETRO_BASE=donnees/exemple.sqlite uv run python -m retro.api
```

Pour voir ses modifications du site sans le reconstruire, ajouter `RETRO_ORIGINE=http://localhost:5173`
devant la dernière commande, lancer en plus `npm run dev` dans le dossier `site` et ouvrir
<http://localhost:5173>. Rétro refuse les inscriptions et les connexions envoyées depuis une autre adresse
que `RETRO_ORIGINE`.

### API

Elle lit les relevés sans pouvoir les modifier. Sans être connecté au site, elle répond 401. Pour la voiture d'un
autre compte, elle répond 404, comme si elle n'existait pas. Les positions sont renvoyées chiffrées : seul le navigateur
du propriétaire les ouvre.

| Adresse | Contenu |
|---|---|
| `/api/mentions` | Responsable des données, contact et hébergeur ; la seule lisible sans compte, avec `/api/session` |
| `/api/vehicules` | Véhicules suivis par le compte connecté, ou qui ont un historique ; `connecte` vaut `false` s'ils ne transmettent rien |
| `/api/vehicules/{id}/etat` | Dernier état connu, ou `null` sans relevé |
| `/api/vehicules/{id}/kilometrage` | Évolution du kilométrage |
| `/api/vehicules/{id}/releves?depuis=2026-12-01T00:00:00Z` | Relevés depuis une date, ou jusqu'à `jusqua`, avec le dernier état connu avant et le premier après ; le site en déduit les trajets |

### Tests

```sh
uv run pytest
cd site && npm test
```
