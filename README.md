# Rétro

Historique des trajets et du kilométrage des voitures connectées à My Renault.
Le cahier des charges est dans [docs/cahier-des-charges.md](docs/cahier-des-charges.md).

## Collecteur

Le collecteur relève l'état des véhicules du compte toutes les 10 minutes
(`RETRO_INTERVALLE`, 300 secondes au minimum) : kilométrage, position, carburant
et autonomie. Il n'envoie aucune commande aux véhicules.

```sh
docker compose run --rm collecteur python -m retro.connexion   # une seule fois
docker compose up -d
```

La connexion demande l'identifiant et le mot de passe My Renault, puis n'enregistre
que le jeton de session, dans un fichier lisible par son seul propriétaire. Le mot
de passe n'est jamais écrit. Si le collecteur signale un accès expiré, relancez la
connexion.

Sans Docker : `uv run python -m retro.connexion` puis `uv run python -m retro.collecteur`.

## API

L'API lit les relevés du collecteur, sans pouvoir les modifier. Il n'y a pas encore de comptes :
elle n'est accessible que depuis cet ordinateur, sur le port 8000 (`RETRO_PORT` pour en changer).

```sh
uv run python -m retro.api
```

| Adresse | Contenu |
|---|---|
| `/api/vehicules` | Véhicules du compte ; `connecte` vaut `false` s'ils ne transmettent rien |
| `/api/vehicules/{id}/etat` | Dernier état connu, ou `null` sans relevé |
| `/api/vehicules/{id}/kilometrage` | Évolution du kilométrage |
| `/api/vehicules/{id}/releves?depuis=2026-12-01T00:00:00Z` | Relevés depuis une date, ou jusqu'à `jusqua` ; le site en déduit les trajets |

## Site

Le site affiche les relevés que lui donne l'API, qui doit être lancée. Le fond de carte, les polices
et les bibliothèques sont servis par Rétro : le navigateur ne contacte aucun service tiers.

```sh
cd site && npm install && npm run dev
```

Le site s'ouvre ensuite sur <http://localhost:5173>. Il n'y a pas encore de comptes : ne pas l'ouvrir au réseau.

### Fond de carte

À télécharger une seule fois, avec `pmtiles` (`brew install pmtiles`), pour la zone où roule la voiture :

```sh
outils/carte.sh exemple               # Lyon
outils/carte.sh 3.6,44.1,7.2,46.5     # une autre zone : ouest,sud,est,nord en degrés
outils/carte.sh france                # France métropolitaine, pour le serveur (plusieurs Go)
```

Le fournisseur du fond de carte voit la zone demandée : mieux vaut une région entière que les
alentours de son domicile.

### Essayer sans voiture

```sh
uv run python -m outils.exemple                              # crée une base de données inventées
RETRO_BASE=donnees/exemple.sqlite uv run python -m retro.api
```

## Tests

```sh
uv run pytest
cd site && npm test
```
