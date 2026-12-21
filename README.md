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

## Site

Le site affiche pour l'instant des données d'exemple. Le fond de carte, les polices et les
bibliothèques sont servis par Rétro : le navigateur ne contacte aucun service tiers.

```sh
outils/carte.sh exemple   # une seule fois : fond de carte de Lyon (nécessite pmtiles, brew install pmtiles)
cd site && npm install && npm run dev
```

Sur le serveur, `outils/carte.sh france` télécharge la France métropolitaine (plusieurs Go).

## Tests

```sh
uv run pytest
cd site && npm test
```
