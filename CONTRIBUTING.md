# Contribuer à Rétro

Après avoir cloné le dépôt, activer la vérification des messages de commit :

```sh
git config core.hooksPath .githooks
```

Les messages suivent [Conventional Commits](https://www.conventionalcommits.org/fr/v1.0.0/) : `type(portée facultative): description`.

| Type | Usage |
|---|---|
| `feat` | Nouvelle fonctionnalité |
| `fix` | Correction de bug |
| `docs` | Documentation |
| `style` | Mise en forme du code, sans effet sur son comportement |
| `refactor` | Réorganisation du code, sans nouvelle fonction ni correction |
| `perf` | Amélioration des performances |
| `test` | Tests |
| `build` | Dépendances, construction du projet |
| `ci` | Intégration continue |
| `chore` | Autre tâche d'entretien |
| `revert` | Annulation d'un commit |

Un `!` avant les deux-points signale un changement incompatible : `feat!: change le format d'export`.

## Parcours d'une évolution

| Branche | Rôle |
|---|---|
| `main` | Version stable, protégée : modifiable uniquement par pull request |
| `dev` | Branche par défaut, où se rassemblent les évolutions |
| `type/numéro-sujet` | Branche de travail liée à un ticket, par exemple `feat/12-carte-trajets` |

1. Créer un ticket qui décrit le besoin.
2. Créer la branche depuis le ticket, à partir de `dev` :

   ```sh
   gh issue develop 12 --base dev --name feat/12-carte-trajets --checkout
   ```

3. Ouvrir une pull request vers `dev`, avec un titre au format Conventional Commits et `Closes #12` dans la description.
4. Une fois le contrôle réussi, fusionner en **squash** et supprimer la branche. Le ticket se ferme automatiquement.
5. Quand `dev` est stable, ouvrir une pull request de `dev` vers `main` et la fusionner avec un **merge commit**, sans supprimer `dev`.

## Essayer sans voiture

Il faut [uv](https://docs.astral.sh/uv/getting-started/installation/), [Node.js 26](https://nodejs.org) et
[pmtiles](https://docs.protomaps.com/pmtiles/cli) pour la carte. `retro.api` lance le site sans la collecte, ici avec des données
inventées, autour de Lyon :

```sh
(cd site && npm ci && npm run build)
outils/carte.sh exemple
uv run python -m outils.exemple
RETRO_BASE=donnees/exemple.sqlite uv run python -m retro.api
```

Pour voir ses modifications du site sans le reconstruire, ajouter `RETRO_ORIGINE=http://localhost:5173`
devant la dernière commande, lancer en plus `npm run dev` dans le dossier `site` et ouvrir
<http://localhost:5173>. Rétro refuse les inscriptions et les connexions envoyées depuis une autre adresse
que `RETRO_ORIGINE`.

## API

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

## Tests

```sh
uv run pytest
cd site && npm test
```
