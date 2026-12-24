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

Si la passkey est perdue, choisir « J'ai perdu ma passkey » et taper un code : il permet d'en enregistrer une
nouvelle, puis ne sert plus. En dernier recours, sans passkey ni code, cette commande crée un code de secours
pour le compte choisi dans la liste :

```sh
docker compose exec site python -m retro.comptes   # avec Docker
uv run python -m retro.comptes                     # sans Docker
```

Plusieurs personnes peuvent créer un compte, et chacune ne voit que ses voitures. Si une voiture change de
propriétaire, le nouveau part d'un historique vide.

**Ne pas encore mettre Rétro en ligne** : tout le monde pourrait s'y inscrire.

### 3. Connecter son compte My Renault

Une seule fois, après avoir créé son compte Rétro, dans un autre terminal :

```sh
docker compose exec collecteur python -m retro.connexion   # avec Docker
uv run python -m retro.connexion                           # sans Docker
```

La connexion demande l'identifiant et le mot de passe My Renault, puis n'enregistre que le jeton de
session, chiffré. Le mot de passe n'est jamais écrit.
La voiture apparaît une minute plus tard au maximum, sans rien relancer. Seul le compte Rétro choisi la voit.

Pour l'instant, Rétro ne relève qu'un compte My Renault à la fois.

### 4. Télécharger le fond de carte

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

- Rétro relève le kilométrage, la position, le carburant et l'autonomie toutes les 10 minutes
  (`RETRO_INTERVALLE`, 300 secondes au minimum). Il n'envoie aucune commande aux véhicules.
- **Rien n'est relevé quand l'ordinateur est éteint ou en veille.** Les trajets faits pendant ce temps
  sont regroupés en un seul, avec des heures approximatives.
- Si Rétro signale un accès expiré, refaire la connexion : la collecte reprend dans l'heure.
- Les relevés faits avec Docker et sans Docker sont séparés : mieux vaut garder la même façon de lancer Rétro.

## Protéger l'accès à sa voiture

Le jeton My Renault donne accès à la position de la voiture et à ses commandes. Rétro le chiffre dans
`secrets/renault.json`, avec une clé créée à la connexion et rangée à part : dans `~/.config/retro/cles`, ou dans le
volume `cles` avec Docker.

- **Ne pas sauvegarder la clé avec le reste** : ensemble, ils ouvrent l'accès. Sur Mac, Rétro retire lui-même la clé
  des sauvegardes de Time Machine ; avec un autre outil, exclure ce dossier. Une clé perdue n'est pas grave : la
  collecte ne redémarre pas, l'historique reste consultable, et il suffit de refaire la connexion à My Renault.
- **Chiffrer le disque de l'ordinateur** (FileVault sur Mac) : une copie du disque entier contient aussi la clé.
- **Changer de clé**, sans refaire la connexion ni arrêter Rétro :

```sh
docker compose exec collecteur python -m retro.cle   # avec Docker
uv run python -m retro.cle                           # sans Docker
```

Avec et sans Docker, Rétro garde deux accès séparés. Si une des deux façons ne sert plus, supprimer son accès :
`secrets/renault.json`, ou le volume `secrets`.

### Si un accès est volé

Changer de clé ne suffit pas : le voleur a peut-être déjà lu le jeton.

Même chose si le dossier `secrets` a été copié ou sauvegardé par une version de Rétro qui ne le chiffrait pas encore.

1. Fermer toutes les sessions My Renault, celle du voleur comprise :

   ```sh
   docker compose exec collecteur python -m retro.deconnexion   # avec Docker
   uv run python -m retro.deconnexion                           # sans Docker
   ```

   Si la commande échoue, ou si le mot de passe a pu être volé lui aussi, choisir « Mot de passe oublié » sur le site
   ou l'application My Renault et en enregistrer un nouveau.
2. Se reconnecter dans l'application My Renault, refaire la connexion de Rétro, puis relancer Rétro. Une nouvelle clé
   est créée au passage.

D'après SAP, qui gère ces comptes pour Renault, ces deux moyens ferment les sessions sur tous les appareils. **Cela n'a
pas été vérifié avec un vrai compte.** `uv run python -m outils.test_annulation` permet de le faire. Un accès que le
voleur venait d'ouvrir peut encore marcher un moment, dont on ne connaît pas la limite.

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
autre compte, elle répond 404, comme si elle n'existait pas.

| Adresse | Contenu |
|---|---|
| `/api/vehicules` | Véhicules du compte connecté ; `connecte` vaut `false` s'ils ne transmettent rien |
| `/api/vehicules/{id}/etat` | Dernier état connu, ou `null` sans relevé |
| `/api/vehicules/{id}/kilometrage` | Évolution du kilométrage |
| `/api/vehicules/{id}/releves?depuis=2026-12-01T00:00:00Z` | Relevés depuis une date, ou jusqu'à `jusqua` ; le site en déduit les trajets |

### Tests

```sh
uv run pytest
cd site && npm test
```
