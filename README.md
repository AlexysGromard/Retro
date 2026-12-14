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

## Tests

```sh
uv run pytest
```
