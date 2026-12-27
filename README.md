<p align="center">
  <img src="docs/images/banniere.webp" alt="Rétro : les trajets de votre Renault, sous votre clé. La page d'une voiture sur ordinateur et sur téléphone, avec son kilométrage, sa position et ses distances par semaine.">
</p>

<p align="center">
  <a href="https://github.com/AlexysGromard/Retro/actions/workflows/tests.yml"><img src="https://github.com/AlexysGromard/Retro/actions/workflows/tests.yml/badge.svg?branch=dev" alt="Résultat des tests"></a>
  <a href="#lia-dans-ce-projet"><img src="https://img.shields.io/badge/d%C3%A9velopp%C3%A9_avec-Claude-5a3b77" alt="Développé avec Claude"></a>
  <a href="#lia-dans-ce-projet"><img src="https://img.shields.io/badge/IA_dans_l'application-aucune-d05363" alt="Aucune IA dans l'application"></a>
  <a href="#où-en-est-le-projet"><img src="https://img.shields.io/badge/%C3%A9tat-en_essai-8a8794" alt="Projet en essai"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-AGPL--3.0-22304f" alt="Licence AGPL-3.0"></a>
</p>

**Rétro garde l'historique de votre voiture connectée à My Renault** : ses trajets, son kilométrage, ses pleins et l'endroit où elle
est garée. Il tourne chez vous, sur votre ordinateur, et s'installe comme une application.

Projet personnel et non commercial, **sans lien avec Renault**.

## Ce que fait Rétro

<table>
  <tr>
    <td width="33%"><img src="docs/images/trajets.webp" alt="La carte avec le dernier trajet, et la liste des trajets précédents"></td>
    <td width="33%"><img src="docs/images/distances.webp" alt="Les kilomètres parcourus chaque semaine, en barres, et le kilométrage sur 12 mois"></td>
    <td width="33%"><img src="docs/images/protege.webp" alt="Une position est chiffrée dès son arrivée, puis ouverte seulement par l'appareil de son propriétaire"></td>
  </tr>
  <tr>
    <td align="center"><b>Vos trajets</b><br>Départ, arrivée, durée et distance</td>
    <td align="center"><b>Vos kilomètres</b><br>Par jour, semaine ou mois</td>
    <td align="center"><b>Votre clé</b><br>Les lieux enregistrés sont illisibles sans vous</td>
  </tr>
</table>

- **Retrouver sa voiture** : dernière position connue, appel de phares et klaxon.
- **Suivre son carburant** : les pleins sont reconnus, et leur prix estimé avec les prix officiels des stations.
- **Suivre plusieurs voitures**, visibles seulement dans le compte qui les suit.
- **Reprendre ses données** en CSV ou en JSON, et tout effacer quand on veut.

Les fonctions dépendent de ce que la voiture transmet. Les trajets sont tracés en ligne droite : Renault ne donne que la
position à l'arrêt, pas l'itinéraire. Les données de ces images sont inventées.

## Ce qui protège vos données

- **Vos lieux sont chiffrés** dès leur arrivée. Seules vos passkeys et vos codes de récupération les ouvrent, dans votre navigateur.
- **Pas de mot de passe Rétro** : on se connecte avec son empreinte, son visage ou le code de son appareil.
- **Votre mot de passe My Renault n'est jamais enregistré.** Rétro garde l'accès que Renault donne en échange, chiffré.
- **Aucun traceur, aucun service tiers** dans le navigateur, pas même pour la carte.

Tout n'est pas caché pour autant : la personne qui héberge Rétro peut lire les dates et le kilométrage, et l'accès à My Renault donne
la position actuelle. Les preuves et les limites sont dans [Sécurité](docs/securite.md) et [Données personnelles](docs/donnees-personnelles.md).

## L'IA dans ce projet

**Rétro a été développé avec Claude, l'IA d'Anthropic.** Elle a écrit l'essentiel du code, des tests et de la documentation.
Autant le dire clairement, et expliquer ce qui l'encadre :

- **Une personne décide.** Elle choisit les fonctions, juge le résultat, et rien ne rejoint le projet sans son accord.
- **Aucune IA dans l'application.** Vos trajets, vos positions et vos accès ne sont envoyés à aucune IA.
- **Chaque changement passe plus de 800 tests automatiques.** Ce qui se voit sur le site est aussi essayé dans un vrai navigateur.
  Ces essais utilisent des données inventées et un faux Renault.
- **Les changements importants sont relus** une seconde fois par l'IA, à la recherche d'erreurs et de failles.
- **Les failles connues** des bibliothèques utilisées sont recherchées à chaque changement et chaque semaine.

Cela ne garantit pas l'absence d'erreurs, et **personne d'extérieur au projet n'a encore contrôlé le code**. Il est public : chacun
peut le lire et [signaler un problème](https://github.com/AlexysGromard/Retro/issues), sans y mettre de donnée personnelle.

## Essayer Rétro

Il faut [Docker](https://docs.docker.com/get-started/get-docker/), version 28 ou plus récente.

```sh
git clone https://github.com/AlexysGromard/Retro.git
cd Retro
docker compose up -d
```

1. Ouvrir <http://localhost:8000> et créer son compte, avec une passkey.
2. Connecter son compte My Renault et choisir les voitures à suivre.
3. [Télécharger le fond de carte](docs/guide.md#5-télécharger-le-fond-de-carte) de sa région.

Sans Renault sous la main, on peut l'[essayer avec des données inventées](CONTRIBUTING.md#essayer-sans-voiture).

> **Ne pas mettre Rétro en ligne pour l'instant** : toute personne qui a l'adresse pourrait s'y inscrire.

## Où en est le projet

Rétro fonctionne sur un ordinateur, pour quelques personnes qui l'essaient. Restent à faire :

- le mettre en ligne, sur invitation ([#26](https://github.com/AlexysGromard/Retro/issues/26)), ce qui permettra de l'installer sur un téléphone ;
- envoyer des notifications ([#65](https://github.com/AlexysGromard/Retro/issues/65)) ;
- essayer l'appel de phares et le klaxon sur une vraie voiture.

Rétro ne passe pas par un accès officiel de Renault, mais par la bibliothèque [renault-api](https://github.com/hacf-fr/renault-api).
Il peut donc cesser de marcher si Renault change son service.

## Pour aller plus loin

| Document | Contenu |
|---|---|
| [Guide](docs/guide.md) | Installation détaillée, usage au quotidien, protection de ses accès |
| [Sécurité](docs/securite.md) | Ce qui a été contrôlé, avec les preuves et les limites |
| [Données personnelles](docs/donnees-personnelles.md) | Ce que Rétro garde, pourquoi et combien de temps |
| [En cas d'incident](docs/incident.md) | Que faire si un accès est volé |
| [Cahier des charges](docs/cahier-des-charges.md) | Les besoins et les choix techniques |
| [Contribuer](CONTRIBUTING.md) | Lancer Rétro pour le modifier, tests et API |

Python et FastAPI pour le serveur, React et TypeScript pour le site, SQLite pour les données, MapLibre et OpenStreetMap pour la carte.

## Licence

Rétro est publié sous licence [AGPL-3.0](LICENSE). Chacun peut l'utiliser, le modifier et l'héberger. En échange, une personne qui
distribue Rétro, ou qui en propose une version modifiée en ligne, doit en donner le code aux utilisateurs, sous la même licence.

La licence ne couvre ni les marques, ni les images de voitures fournies par Renault.

---

<sub>Renault, My Renault et les noms de modèles appartiennent à Renault. Claude est une marque d'Anthropic. Rétro n'est ni affilié à ces
entreprises, ni approuvé par elles.</sub>
