# Rétro - Cahier des charges

> Ce document est la référence du projet. Il vit dans le dépôt Git : toute évolution du besoin passe par une modification de ce fichier (commit ou pull request), et l'historique Git fait office de suivi des versions.

---

## Sommaire

1. [Contexte](#1-contexte)
2. [Objectifs](#2-objectifs)
3. [Périmètre](#3-périmètre)
4. [Utilisateurs et récits utilisateurs](#4-utilisateurs-et-récits-utilisateurs)
5. [Exigences fonctionnelles](#5-exigences-fonctionnelles)
6. [Exigences non fonctionnelles](#6-exigences-non-fonctionnelles)
7. [Contraintes et hypothèses](#7-contraintes-et-hypothèses)
8. [Architecture envisagée](#8-architecture-envisagée)
9. [Risques](#9-risques)
10. [Planning par jalons](#10-planning-par-jalons)
11. [Critères d'acceptation](#11-critères-dacceptation)
12. [Points ouverts](#12-points-ouverts)
13. [Glossaire](#13-glossaire)
14. [Références](#14-références)

---

## 1. Contexte

Rétro s'adresse à tous les clients Renault dont la voiture est rattachée à un compte My Renault, quel que soit le modèle. Chacun y connecte son véhicule pour retrouver l'historique de ses trajets, suivre son kilométrage et déclencher quelques commandes à distance.

Les données disponibles varient selon le modèle, l'équipement et les services connectés actifs : Rétro s'adapte à ce que chaque véhicule fournit.

## 2. Objectifs

| ID | Objectif |
|---|---|
| OBJ-1 | Permettre à chaque client de visualiser sur une carte l'historique de ses trajets. |
| OBJ-2 | Suivre l'évolution du kilométrage dans le temps (jour, semaine, mois, année). |
| OBJ-3 | Afficher l'image de sa propre voiture et déclencher le klaxon et l'appel de phares depuis le site, si le véhicule le permet. |
| OBJ-4 | Conserver les données de chaque utilisateur sur le long terme, en lui en laissant la maîtrise (export, suppression). |
| OBJ-5 | Fonctionner avec tout véhicule Renault rattaché à un compte My Renault, sans installation technique pour l'utilisateur. |

## 3. Périmètre

### Dans le périmètre

- Tout client Renault disposant d'un compte My Renault avec au moins un véhicule, quel que soit le modèle ou la motorisation.
- Plusieurs utilisateurs, chacun pouvant suivre un ou plusieurs véhicules de son compte.
- Adaptation des fonctions aux données et commandes disponibles pour chaque véhicule.
- Stockage historisé des relevés et reconstitution des trajets.
- Site web avec un espace privé par utilisateur : carte des trajets, suivi du kilométrage, image de la voiture avec commandes.

### Hors périmètre

- Suivi GPS en temps réel ou tracé continu du trajet (l'API ne le permet pas).
- Véhicules non rattachés à un compte My Renault.
- Partage d'un véhicule ou de ses trajets entre utilisateurs.
- Exploitation commerciale.
- Commandes autres que le klaxon et l'appel de phares (verrouillage, climatisation, etc.).
- Application mobile native, distribuée par l'App Store ou Google Play : le site s'installe depuis le navigateur (EF-53).

## 4. Utilisateurs et récits utilisateurs

Un seul profil : **le client Renault**, qui dispose d'un compte My Renault et d'au moins un véhicule rattaché, connecté depuis un ordinateur ou un téléphone.

| ID | Récit utilisateur |
|---|---|
| US-1 | En tant que client, je veux voir mes trajets récents sur une carte pour savoir où je suis allé. |
| US-2 | En tant que client, je veux filtrer les trajets par période pour retrouver un déplacement précis. |
| US-3 | En tant que client, je veux voir mon kilométrage actuel et son évolution pour anticiper l'entretien et estimer mon kilométrage annuel. |
| US-4 | En tant que client, je veux voir où est garée ma voiture en ce moment. |
| US-5 | En tant que client, je veux voir ma voiture et faire klaxonner ou clignoter les phares pour la retrouver sur un parking. |
| US-6 | En tant que client, je veux être le seul à pouvoir accéder à mes données et déclencher les commandes de ma voiture. |
| US-7 | En tant que client, je veux créer un compte et connecter ma voiture My Renault simplement, sans compétence technique. |
| US-8 | En tant que client, je veux choisir le véhicule affiché si j'en ai plusieurs. |
| US-9 | En tant que client, je veux savoir quelles fonctions sont disponibles pour ma voiture. |
| US-10 | En tant que client, je veux pouvoir déconnecter ma voiture, exporter mes données et supprimer mon compte. |

## 5. Exigences fonctionnelles

Priorités : **M** = indispensable (MVP), **S** = souhaitable, **C** = bonus.

### 5.1 Collecte des données

| ID | Exigence | Priorité |
|---|---|---|
| EF-01 | Pour chaque véhicule connecté, le backend relève à intervalle régulier (5 min par défaut, 5 au minimum, paramétrable) le kilométrage, la dernière position GPS et, si disponibles, l'autonomie, le niveau de carburant ou de batterie et l'état de verrouillage. La position est chiffrée avant d'être enregistrée (ENF-09) ; tant que l'utilisateur n'a pas de clé, elle n'est pas enregistrée et le site le dit. | M |
| EF-02 | Chaque relevé est horodaté, associé à son véhicule et enregistré dans la base de données de Rétro. | M |
| EF-03 | Un relevé identique au précédent (même kilométrage, même position) n'est pas dupliqué ; seul l'horodatage de dernière vérification est mis à jour. Le collecteur compare avec la dernière position qu'il a vue, gardée en mémoire ; après un redémarrage, avec la date que le véhicule lui donne. Aucune empreinte de la position n'est enregistrée. | S |
| EF-04 | En cas d'échec de collecte (cloud Renault indisponible, accès expiré), l'erreur est journalisée et la collecte reprend au cycle suivant, sans bloquer celle des autres véhicules. Si l'accès a expiré ou été révoqué, l'utilisateur est invité à reconnecter son compte. | M |

### 5.2 Trajets

| ID | Exigence | Priorité |
|---|---|---|
| EF-10 | Un trajet est détecté lorsque, entre deux relevés, le kilométrage augmente **et** la position change. Si la voiture est revenue à son point de départ, le trajet est un aller-retour. Un arrêt d'au moins 10 minutes sépare deux trajets. Un arrêt plus court aussi, à partir de 3 minutes environ, si un relevé l'a vu et si le véhicule date ses positions. | M |
| EF-11 | Un trajet comporte : point de départ, point d'arrivée, heure de départ et d'arrivée estimées, distance (écart de kilométrage). | M |
| EF-12 | La carte affiche les trajets sous forme de lignes entre départ et arrivée. | M |
| EF-13 | La carte affiche un itinéraire routier probable calculé avec un moteur de routage (OSRM). | C |
| EF-14 | L'utilisateur peut filtrer les trajets par période (jour, semaine, mois, plage personnalisée) et passer à la précédente ou à la suivante. La carte, la liste et la distance totale changent ensemble. Un trajet compte le jour de son arrivée. La période est gardée dans l'adresse de la page, sans être envoyée au serveur. | S |
| EF-15 | Un clic sur un trajet affiche son détail (heures, durée, distance, adresses si géocodage disponible). | S |
| EF-16 | La carte affiche la position actuelle du véhicule. | M |

### 5.3 Kilométrage

| ID | Exigence | Priorité |
|---|---|---|
| EF-20 | Le site affiche le kilométrage actuel et la date du dernier relevé. | M |
| EF-21 | Le site affiche un graphique de l'évolution du kilométrage dans le temps. | M |
| EF-22 | Le site affiche les distances parcourues par jour, semaine (du lundi au dimanche) et mois, à l'heure locale. Une période sans relevé est signalée, jamais comptée comme zéro ; ses kilomètres s'ajoutent à la période du relevé suivant, qui le dit. La somme des distances est égale à l'écart du compteur. | S |
| EF-23 | Le site affiche une projection du kilométrage annuel. | C |
| EF-24 | Le site reconnaît un plein quand la jauge monte d'au moins 4 litres, et en estime la date, la station, les litres, le prix au litre et le total, avec le budget du mois et la consommation aux 100 km. La station est cherchée à 200 m au plus du dernier arrêt, parmi celles qui vendent le carburant choisi par l'utilisateur. Dans le doute, elle est dite inconnue. Rien ne s'affiche si le véhicule ne transmet pas son carburant. | S |
| EF-25 | L'utilisateur peut corriger la station, les litres et le montant d'un plein, puis revenir aux estimations. | S |

### 5.4 Image de la voiture et commandes

| ID | Exigence | Priorité |
|---|---|---|
| EF-30 | Le site affiche l'image que My Renault donne pour chaque véhicule suivi, dans sa couleur et avec ses jantes. Sans image, il affiche une silhouette. | S |
| EF-31 | Un bouton déclenche l'appel de phares ; une animation le montre sur la voiture pendant quelques secondes. | S |
| EF-32 | Un bouton déclenche le klaxon ; l'interface affiche un retour visuel (et sonore optionnel). | S |
| EF-33 | Chaque commande demande une confirmation avant envoi. | M (si EF-31/32) |
| EF-34 | L'état de verrouillage et des portes est affiché à côté de la voiture, si les données sont disponibles pour le véhicule (ce n'est pas le cas de la Clio VI, voir 7.3). | C |
| EF-35 | L'interface indique clairement le résultat d'une commande (envoyée, refusée ou sans réponse). Sans réponse, elle n'est jamais renvoyée : la voiture l'a peut-être reçue. | S |

> L'API ne renvoie pas l'état réel des phares : l'animation est déclenchée par la commande envoyée, pas par l'état du véhicule.

### 5.5 Comptes et véhicules

| ID | Exigence | Priorité |
|---|---|---|
| EF-40 | Un client peut créer un compte Rétro, se connecter et se déconnecter. La connexion se fait uniquement par passkey : Rétro ne propose aucun mot de passe. | M |
| EF-41 | L'utilisateur connecte son compte My Renault depuis le site, avec le code reçu par e-mail si Renault en demande un, et choisit les véhicules à suivre. Rien n'est relevé avant ce choix. Une reconnexion garde l'historique et les véhicules choisis. Changer ce choix demande une passkey vérifiée depuis moins de 5 minutes. | M |
| EF-42 | Rétro détecte les données et commandes disponibles pour chaque véhicule ; les fonctions indisponibles sont masquées ou signalées comme telles. Un véhicule du compte qui ne transmet aucune donnée est affiché comme non connecté, sans bloquer les autres. | M |
| EF-43 | L'utilisateur peut passer d'un véhicule à l'autre. | S |
| EF-44 | L'utilisateur peut déconnecter son compte My Renault, ce qui arrête la collecte et supprime l'accès enregistré. L'historique reste consultable. Le site dit d'abord ce qui sera perdu, redemande la passkey, et propose de demander à Renault de fermer les sessions du compte. | M |
| EF-45 | L'utilisateur peut supprimer son compte et toutes ses données : relevés, trajets, passkeys, codes, sessions et accès My Renault. Même avertissement, même passkey et même choix que pour EF-44. | M |
| EF-46 | L'utilisateur peut exporter ses relevés et ses trajets dans un format courant (CSV ou JSON). | S |
| EF-47 | L'utilisateur peut enregistrer plusieurs passkeys, les nommer et les supprimer. Après la création du compte, le site l'invite à en ajouter une seconde, pour ne pas perdre l'accès en changeant d'appareil. | M |
| EF-48 | Rétro ne demande aucune adresse e-mail. À la création du compte, il génère 10 codes de récupération à usage unique, affichés une seule fois et téléchargeables en PDF avec l'identifiant du compte. Un code sert à enregistrer une nouvelle passkey, puis il est invalidé. Un utilisateur connecté peut aussi s'en servir pour ouvrir ses positions, sans l'user. L'utilisateur peut regénérer ses codes, ce qui annule les précédents ; s'il n'a pas pu ouvrir ses positions, les nouveaux ne rouvrent que le compte, et les précédents ouvrent encore les positions. Après une récupération, le site demande quelles passkeys l'utilisateur n'a plus, et les supprime. « Mon compte » indique quand un code a servi pour la dernière fois. L'inscription précise que perdre ses passkeys et ses codes fait perdre le compte et l'historique des positions. | M |
| EF-49 | Avec une passkey qui ne sait pas ouvrir des données chiffrées (extension PRF absente), tout reste accessible sauf les positions. Le site le dit clairement et propose d'ajouter une autre passkey ou d'utiliser un code. | M |
| EF-50 | Les positions et les trajets sont effacés automatiquement après 12 mois, durée que l'utilisateur peut changer (1, 3, 6, 12 ou 24 mois). Il reste ensuite un kilométrage par jour, sans heure. Une voiture garée garde sa dernière position tant que Renault la transmet. Réduire la durée efface aussitôt ce qui dépasse, après un avertissement et une passkey vérifiée depuis moins de 5 minutes. | M |
| EF-51 | Une page lisible sans compte dit ce que Rétro garde, pourquoi, combien de temps et qui en répond, avec les mentions légales et des conditions d'utilisation courtes. L'essentiel est rappelé avant la connexion à My Renault, avec la demande de prévenir les autres conducteurs. | M |
| EF-52 | Un visiteur sans compte arrive sur une page de présentation : ce que fait Rétro, montré avec des données inventées, ce qui protège ses positions, et ce que la personne qui gère Rétro peut voir quand même. Les animations durent moins de 5 secondes, ne se répètent pas et disparaissent si l'appareil demande moins de mouvement. | S |
| EF-53 | Rétro s'installe sur l'écran d'accueil d'un iPhone, d'un téléphone Android ou d'un ordinateur, et s'ouvre alors sans barre d'adresse. Une page explique comment faire. Sans réseau, il le dit. Aucun trajet n'est gardé sur l'appareil pour être lu sans réseau. | S |

## 6. Exigences non fonctionnelles

### 6.1 Sécurité

| ID | Exigence |
|---|---|
| ENF-01 | Les données et commandes sont accessibles uniquement après authentification, et chaque utilisateur n'accède qu'à ses propres véhicules. Pour le véhicule d'un autre, Rétro répond comme s'il n'existait pas. |
| ENF-02 | Rétro ne conserve jamais le mot de passe My Renault ; seuls les jetons d'accès nécessaires à la collecte sont enregistrés, chiffrés. Le mot de passe est transmis à Renault ; si un code est demandé, il reste en mémoire 10 minutes au plus. Le site chiffre les jetons avec une clé publique, et seul le collecteur a la clé qui les relit. Connecter un compte demande une passkey vérifiée depuis moins de 5 minutes, et le nombre de tentatives est limité. |
| ENF-08 | Rétro n'enregistre que la clé publique de chaque passkey ; aucun mot de passe Rétro n'existe. La passkey est liée au domaine du site, ce qui protège de l'hameçonnage. Le serveur ne reçoit jamais un code de récupération, seulement une valeur que le navigateur en tire ; il n'en enregistre que l'empreinte et limite la fréquence des tentatives. Ajouter, renommer ou supprimer une passkey et remplacer ses codes demandent une passkey vérifiée depuis moins de 5 minutes. Un compte a 20 passkeys au plus, sauf après une récupération, et chaque visiteur peut commencer 60 demandes de passkey en 5 minutes. Le PDF est créé dans le navigateur. |
| ENF-09 | Les positions enregistrées ne peuvent être relues que par leur propriétaire. Son navigateur crée une paire de clés ; Rétro n'a que la clé publique, et la clé privée dans des enveloppes que seuls une passkey ou un code de récupération ouvrent. Ni le secret de la passkey ni le code ne quittent le navigateur. Avec la base et toutes les clés du serveur, aucune position enregistrée n'est lisible. Limites en 8, « Chiffrement des positions ». |
| ENF-03 | Les jetons d'accès Renault restent exclusivement côté backend, jamais dans le navigateur ni dans les journaux. Les clés de chiffrement et autres secrets ne figurent jamais dans le dépôt Git, et la clé des jetons n'est ni dans la base ni dans ses sauvegardes. On peut la changer sans reconnecter les comptes. |
| ENF-04 | L'accès demandé à Renault se limite aux données et commandes utilisées par Rétro, dans la mesure où le mode d'accès le permet. |
| ENF-05 | Le backend n'expose que les appels nécessaires (lecture des données, klaxon, phares) : aucun relais générique vers le cloud Renault. |
| ENF-06 | Les commandes sont limitées en fréquence pour chaque véhicule (une commande par minute, vérifiée par le serveur). |
| ENF-07 | Le site et les échanges avec le cloud Renault passent en HTTPS, que le navigateur retient pendant un an ; la base de données n'est pas exposée sur Internet. |

### 6.2 Fiabilité et performance

| ID | Exigence |
|---|---|
| ENF-10 | La fréquence de collecte respecte les limites du cloud Renault, par compte et pour l'ensemble des utilisateurs ; les appels sont répartis dans le temps. Une voiture n'est jamais relevée plus souvent parce que plusieurs comptes la suivent : ils la relèvent à tour de rôle, sans se copier leurs relevés. |
| ENF-11 | Une indisponibilité du cloud Renault n'empêche pas la consultation de l'historique déjà collecté. |
| ENF-12 | Les pages du site se chargent en moins de 2 s sur une connexion standard. |
| ENF-13 | La base de données est sauvegardée régulièrement. Une sauvegarde est gardée 30 jours au plus : les données supprimées par un utilisateur en ont alors disparu. Restaurer une sauvegarde ne fait pas revenir les comptes supprimés ni les accès retirés entre-temps. |
| ENF-14 | L'ajout d'utilisateurs et de véhicules ne nécessite ni modification du code ni configuration manuelle. |

### 6.3 Ergonomie

| ID | Exigence |
|---|---|
| ENF-20 | Le site est utilisable sur ordinateur et sur téléphone (responsive). |
| ENF-21 | Chaque donnée affichée indique sa fraîcheur (« dernier relevé il y a X min »). |

### 6.4 Juridique et propriété intellectuelle

| ID | Exigence |
|---|---|
| ENF-30 | Le projet reste non commercial. |
| ENF-31 | Le nom, le logo et l'identité visuelle n'utilisent pas les marques Renault ou My Renault, les noms de modèles ni le logo Renault. Ces noms ne servent qu'à indiquer la compatibilité, avec la mention que Rétro n'est pas un service officiel de Renault. |
| ENF-32 | L'image d'une voiture appartient à Renault : elle vient du compte My Renault de son propriétaire, n'est montrée qu'à lui, et ne figure jamais dans le dépôt. La page de présentation peut montrer une image d'exemple de Renault, qui n'est celle d'aucun utilisateur et reste elle aussi hors du dépôt. Aucun fichier interne à Renault n'est utilisé. Le droit de l'afficher est à vérifier avant l'ouverture au public. |
| ENF-33 | Le projet est développé de manière indépendante, sans utiliser de ressources ni d'informations internes de Renault. |
| ENF-34 | Les données de localisation sont des données personnelles traitées conformément au RGPD : information claire, base légale définie, durée de conservation limitée, droits d'accès, d'export et de suppression. Elles ne sont ni vendues ni partagées entre utilisateurs. Les décisions sont notées dans [donnees-personnelles.md](donnees-personnelles.md). Le nom et l'adresse du responsable sont des réglages du serveur, jamais écrits dans le dépôt. |
| ENF-35 | Le service publie des conditions d'utilisation et une politique de confidentialité avant son ouverture au public. |
| ENF-36 | Le navigateur ne contacte aucun service tiers : fond de carte, polices, icônes et bibliothèques sont servis par Rétro, pour qu'aucun tiers n'apprenne où se trouvent les véhicules. |

## 7. Contraintes et hypothèses

### 7.1 Contraintes

- **Accès aux données Renault** : `renault-api` repose sur une API privée de Renault qui peut évoluer sans préavis et dont l'usage pour un service public reste à valider. Une voie officielle est à étudier en priorité (voir H-4).
- **Véhicules hétérogènes** : les données et commandes disponibles dépendent du modèle, de l'équipement et des services connectés actifs.
- **Pas de temps réel** : l'API fournit la dernière position connue, pas un flux GPS.
- **Historique** : Rétro reconstitue l'historique à partir de ses propres relevés ; les trajets antérieurs à la connexion du véhicule ne sont pas disponibles.
- **Infrastructure existante** : VPS OVH (Ubuntu, Docker).

### 7.2 Hypothèses à valider

| ID | Hypothèse | Moyen de validation | Statut |
|---|---|---|---|
| H-1 | La position est mise à jour principalement à l'arrêt du véhicule, quel que soit le modèle. | Collecter pendant 1 à 2 semaines sur plusieurs modèles et analyser la fréquence de changement de position. | Constaté sur un aller-retour en Clio VI : une seule position par trajet, datée de l'arrivée, disponible chez Renault moins de 6 minutes après. À confirmer avec d'autres trajets et d'autres modèles : une voiture qui enverrait sa position en route pourrait voir ses trajets coupés dans les bouchons. |
| H-2 | Un intervalle de 5 à 10 min suffit à distinguer les trajets courts consécutifs. | Comparer les trajets détectés avec les trajets réels des testeurs. | Un relevé toutes les 5 min a bien séparé cet aller et ce retour. Un arrêt plus court que l'intervalle peut encore passer inaperçu. |
| H-3 | Les données et commandes disponibles peuvent être détectées automatiquement pour chaque véhicule. | Comparer les réponses obtenues pour plusieurs modèles et motorisations. | Confirmée pour la lecture : chaque donnée indisponible renvoie une erreur distincte (voir 7.3). Appel de phares confirmé ; klaxon à confirmer. |
| H-5 | Le véhicule envoie son niveau de carburant en même temps que sa position, à l'arrivée : un plein se voit donc au trajet suivant. | Comparer un plein réel (heure, litres, montant) avec les relevés. | À vérifier. Les deux cas, à la station ou au trajet suivant, sont prévus. |
| H-4 | Un mode d'accès aux données Renault est techniquement et juridiquement utilisable pour un service ouvert à tous les clients. | Étudier le portail développeur, Data Solutions et le Data Act, puis les conditions d'usage de l'API utilisée par `renault-api` ; vérifier que les commandes sont couvertes. | Techniquement validée avec `renault-api` pour un véhicule ; juridiquement non tranchée. |

### 7.3 Résultats des tests

Tests du 9 décembre 2026 avec `outils/test_connexion.py` (`renault-api` 0.6.3), sur un compte My Renault réel rattaché à deux véhicules : lecture des données, puis appel de phares.

| Véhicule | Données disponibles | Indisponibles |
|---|---|---|
| Clio VI, essence (modèle CL61VP, énergie GASLN) | Kilométrage, carburant restant, autonomie, position GPS avec date du relevé | Verrouillage, état de la batterie, climatisation, pression des pneus, démarrage à distance (`notFound`) |
| Twingo II, diesel (code X442BI) | Aucune | Toutes : accès refusé (`lkcd-authorization.failure`), véhicule sans services connectés |

Constats :

- Les données nécessaires au MVP (kilométrage, position, carburant, autonomie) sont disponibles pour la Clio VI.
- Un compte peut contenir des véhicules qui ne transmettent rien : la liste des véhicules ne suffit pas, il faut tester leurs données (EF-42).
- `renault-api` signale ces deux modèles comme non documentés et utilise des adresses par défaut, qui fonctionnent pour la Clio VI.
- L'appel de phares fonctionne sur la Clio VI : la commande est acceptée et exécutée par le véhicule.
- Le klaxon n'a pas encore été testé sur ce véhicule ; il fonctionne sur une autre Clio VI d'après [hacf-fr/renault-api#2427](https://github.com/hacf-fr/renault-api/issues/2427).

## 8. Architecture envisagée

```
Navigateurs des clients ──HTTPS──▶ Rétro (VPS OVH, Docker)
                                    ├─ Front : carte, graphiques, image
                                    ├─ API backend (comptes, véhicules)
                                    ├─ Collecteur (tâche périodique)
                                    ├─ Connecteur Renault
                                    └─ Base de données
                                             │
                                           HTTPS
                                             │
                                    Cloud Renault (My Renault)
                                             │
                                    Véhicules des clients
```

| Brique | Choix envisagé | Statut |
|---|---|---|
| Site | React, TypeScript, Vite | Décidé |
| Backend / API | Python, FastAPI | Envisagé |
| Collecteur | Conteneur dédié, seul à lire les accès à My Renault ; chaque compte est relevé séparément ; sans Docker, il tourne avec le site dans un même programme | Décidé |
| Connecteur Renault | API officielle si disponible, sinon `renault-api` sous réserve de H-4 | À décider |
| Base de données | SQLite pendant les essais avec quelques testeurs ; PostgreSQL à prévoir si Rétro devient public | Décidé |
| Carte | MapLibre GL + fond de carte Protomaps (fichier PMTiles des données OpenStreetMap, hébergé par Rétro, ENF-36) | Décidé |
| Itinéraires | OSRM (bonus) | Envisagé |
| Graphiques | Recharts | Décidé |
| Image de la voiture | PNG à fond transparent donné par My Renault, téléchargé par le collecteur et servi par Rétro (ENF-36) | Décidé |
| Authentification | Passkeys (WebAuthn) uniquement : `py_webauthn` côté backend, `@simplewebauthn/browser` côté site | Décidé |
| Chiffrement des positions | HPKE (RFC 9180, courbe P-256, AES-256-GCM) : `cryptography` côté backend, `hpke` et Web Crypto côté site ; clé ouverte par l'extension PRF des passkeys | Décidé |
| Déploiement | Docker Compose sur le VPS | Envisagé |

### Accès aux véhicules

- Chaque utilisateur autorise Rétro à accéder à son propre compte My Renault ; aucun équipement domotique n'est requis.
- **Lecture** : le connecteur récupère la liste des véhicules, leurs capacités et leur état courant (kilométrage, position, verrouillage).
- **Commandes** : le connecteur envoie le klaxon et l'appel de phares aux véhicules compatibles. Le site n'a pas la clé des accès : il écrit la demande dans la base, et le connecteur, qui la regarde chaque seconde, l'envoie une seule fois.
- Le connecteur est isolé du reste du backend, afin de pouvoir changer de mode d'accès sans réécrire l'application.

### Modèle de données (première version)

- `utilisateurs` : `id`, `identifiant`, `identifiant_passkey`, `date_creation`, `codes_gardes` (l'utilisateur a dit avoir mis ses codes en lieu sûr), `cle_positions` (clé publique qui chiffre ses positions), `mois_positions` (durée de conservation des trajets, EF-50), `code_utilise_le` (dernier usage d'un code de récupération), `passkeys_a_verifier` (après une récupération, tant que l'utilisateur n'a pas dit quelles passkeys il a encore).
- `passkeys` : `id`, `utilisateur_id`, `identifiant_cle`, `cle_publique`, `compteur`, `nom`, `date_creation`, `derniere_utilisation`, `enveloppe` (clé privée des positions, que seule cette passkey ouvre ; jusqu'à quatre, car son secret change parfois d'un appareil à l'autre), `par_code` (créée avec un code, jusqu'à cette vérification).
- `sessions` : `empreinte`, `utilisateur_id`, `passkey_id`, `date_ouverture`, `derniere_utilisation`. Une session se ferme après 7 jours sans visite, et au bout de 30 jours dans tous les cas.
- `codes_recuperation` : `empreinte`, `utilisateur_id`, `utilise_le`, `enveloppe` (la même clé, que seul ce code ouvre).
- `connexions_renault` : `id`, `utilisateur_id`, `statut` (active, à reconnecter, à valider auprès de Renault), `cle` (nom de la clé qui ouvre l'accès), `acces` (jeton et empreinte de l'identifiant My Renault, chiffrés ensemble ; effacé quand Renault ferme la session), `connectee_le`, `listee_le` (dernière recherche des véhicules).
- `fermetures` : `id`, `compte` (identifiant, sans lien avec `utilisateurs` : le compte est peut-être déjà supprimé), `cle`, `acces` (jeton chiffré), `demandee_le`. Accès retirés du site, que le collecteur doit encore faire annuler par Renault ; effacés dès sa réponse, au premier échec passé 24 heures, ou si le même compte My Renault est reconnecté entre-temps.
- `cle_publique` : `valeur`, avec laquelle le site chiffre les jetons.
- `vehicules` : `id`, `utilisateur_id`, `identifiant_renault`, `modele`, `motorisation`, `suivi` (choisi par l'utilisateur, vide avant son premier choix), `transmet` (fournit des données ou non), `presente` (encore dans le compte My Renault), `carburant` (choisi par l'utilisateur, car Renault ne donne que l'énergie), `capacites`.
- `releves` : `id`, `vehicule_id`, `horodatage`, `kilometrage`, `position` (latitude et longitude, chiffrées ensemble), `autonomie`, `carburant`, `batterie`, `verrouillage`.
- `pleins` : `vehicule_id`, `vu_le` (relevé qui a montré la hausse), `correction` (station, litres et montant saisis par l'utilisateur, chiffrés par son navigateur). Un plein lui-même n'est pas enregistré : comme les trajets, il est recalculé.
- `images` : `vehicule_id`, `adresse` (chez Renault), `contenu` (PNG).
- `positions_en_clair` : positions relevées avant le chiffrement, en attente de la clé de leur propriétaire ; chiffrées puis effacées dès qu'il la crée.
- `commandes` : `id`, `vehicule_id`, `commande` (klaxon / phares), `demandee_le`, `resultat` (demandée, en cours, envoyée, refusée, indisponible sur cette voiture, sans réponse, non envoyée). Effacées avec les relevés.

Les [prix officiels des carburants](https://www.prix-carburants.gouv.fr/rubrique/opendata/) (Licence ouverte) sont dans des fichiers à côté de la base, sans lien avec les utilisateurs. Le collecteur les télécharge pour toute la France ; le navigateur y cherche la station, pour que le serveur n'apprenne pas où la voiture s'est arrêtée.

Un véhicule appartient à un compte Rétro, et non à une connexion My Renault : son historique reste après une déconnexion ou une reconnexion. Si deux comptes suivent la même voiture, chacun a ses propres relevés. Quand une voiture change de propriétaire, le nouveau part donc d'un historique vide, et l'ancien garde le sien, qui s'arrête quand la voiture quitte son compte My Renault.

Les trajets ne sont pas enregistrés : le navigateur les recalcule à partir des relevés. Les positions sont en effet chiffrées avec une clé que seul l'utilisateur détient, et le serveur ne peut pas les relire.

### Chiffrement des positions

- La clé naît dans le navigateur, à l'inscription ou à la première connexion qui suit la mise à jour. Elle n'est jamais remplacée.
- Toutes les passkeys compatibles et tous les codes valables ouvrent la même clé. Un code donne deux valeurs distinctes : l'une rouvre le compte et va au serveur, l'autre ouvre les positions et reste dans le navigateur.
- Le navigateur garde la clé, sous une forme qu'il ne peut pas exporter, jusqu'à la déconnexion.

Ce que cela ne protège pas :

- le serveur voit chaque position au moment du relevé, et garde un accès à My Renault, qui donne la dernière ;
- les dates et le kilométrage restent lisibles ;
- un site modifié par un pirate pourrait voler la clé d'un utilisateur qui l'ouvre ;
- les zones de carte demandées par le navigateur révèlent au serveur ce qui est affiché ;
- une copie de la base et un code, même déjà utilisé, ouvrent ensemble l'historique de cette copie ; les remplacer par des codes qui ouvrent les positions retire les précédents de la base ;
- les positions relevées avant le chiffrement restent lisibles jusqu'à ce que leur propriétaire crée sa clé, et dans les sauvegardes faites avant ;
- sans passkey compatible ni code, l'historique est perdu, et les positions suivantes aussi : il faut supprimer le compte et en créer un autre.

## 9. Risques

| ID | Risque | Impact | Probabilité | Parade |
|---|---|---|---|---|
| R-1 | Renault modifie ou bloque l'accès à son API et la collecte s'arrête pour tous les utilisateurs. | Élevé | Moyenne | Privilégier une voie officielle (H-4) ; connecteur isolé ; collecte tolérante aux pannes (EF-04) ; historique conservé. |
| R-2 | Trajets mal détectés (position trop peu fréquente, trajets fusionnés). | Moyen | Moyenne | Valider H-1 et H-2 avant de développer la carte ; ajuster l'algorithme. |
| R-3 | Le site ou les jetons d'accès sont compromis, exposant la position et les commandes des véhicules de nombreux clients. | Très élevé | Faible | ENF-01 à ENF-09 ; contrôle avant les testeurs ([securite.md](securite.md)), à refaire avant l'ouverture ; marche à suivre en cas de fuite ([incident.md](incident.md)). L'historique des positions reste illisible, même avec la base et toutes les clés du serveur. Un jeton volé s'annule avec `python -m retro.deconnexion` (appel `accounts.logout`) ou un nouveau mot de passe My Renault : toutes les sessions du compte sont fermées. C'est supposé d'après la documentation de SAP, et non vérifié avec un vrai compte. |
| R-4 | Trop de requêtes vers le cloud Renault à mesure que le nombre d'utilisateurs augmente (blocage). | Élevé | Moyenne | ENF-10 ; ouverture progressive. |
| R-5 | Image de la voiture absente chez Renault, ou droit de l'afficher refusé pour un service public. | Faible | Moyenne | Silhouette par défaut (EF-30). |
| R-6 | Aucun mode d'accès ne convient à un service ouvert au public. | Très élevé | À évaluer | Trancher H-4 dès J0, avant de développer le MVP. |
| R-7 | Non-conformité au RGPD (données de localisation de tiers). | Élevé | Moyenne | ENF-09, ENF-34 et ENF-35, EF-50 et EF-51 ; pas d'analyse d'impact pour quelques testeurs, à refaire avant l'ouverture ([pourquoi](donnees-personnelles.md#analyse-dimpact)). |
| R-8 | Données absentes ou différentes selon les modèles. | Moyen | Élevée | EF-42 ; tests sur plusieurs modèles et motorisations. |

## 10. Planning par jalons

| Jalon | Contenu | Critère de fin |
|---|---|---|
| **J0 — Validation** | Choix du mode d'accès aux données Renault ; collecteur minimal testé sur plusieurs modèles avec des propriétaires volontaires. | 1 à 2 semaines de relevés ; H-1 à H-4 tranchées. |
| **J1 — MVP** | Comptes utilisateurs, connexion à My Renault, choix des véhicules, kilométrage actuel et graphique, position actuelle, carte des trajets (lignes droites). Déploiement sur le VPS pour un groupe de testeurs. | Exigences M des sections 5.1 à 5.3 et 5.5 satisfaites. |
| **J2 — Voiture et commandes** | Image de la voiture, commandes klaxon et phares avec confirmation et limite de fréquence. | EF-30 à EF-33 et EF-35 satisfaites. |
| **J3 — Confort** | Filtres de période, détail des trajets, statistiques, export, passage d'un véhicule à l'autre. | Exigences S restantes satisfaites. |
| **Ouverture au public** (après J3) | Conditions d'utilisation, politique de confidentialité, revue de sécurité, ouverture progressive. | Exigences des sections 6.1 et 6.4 satisfaites. |
| **J4 — Bonus** | Itinéraires OSRM, projection annuelle, état des portes. | Exigences C. |

## 11. Critères d'acceptation

Le projet est considéré conforme quand :

- un client peut créer son compte et connecter son véhicule sans aide ni installation technique ;
- le service fonctionne sur plusieurs modèles et motorisations, et n'affiche que les fonctions disponibles pour chacun ;
- un utilisateur ne peut ni consulter ni commander le véhicule d'un autre ;
- la suppression d'un compte efface ses données et ses accès My Renault ;
- pour un véhicule qui transmet sa position, après une semaine d'utilisation normale, chaque trajet réel d'au moins 1 km apparaît sur la carte avec un départ et une arrivée cohérents ;
- le kilométrage affiché correspond à celui de l'application My Renault, à un relevé près ;
- la consultation de l'historique fonctionne même quand le cloud Renault est indisponible ;
- sur un véhicule compatible, un appui sur « Phares », après confirmation, fait clignoter les phares du véhicule et anime la voiture à l'écran ;
- une seconde commande envoyée au même véhicule dans la minute est refusée ;
- sans authentification, aucune page ni aucun appel d'API ne renvoie de donnée d'utilisateur ou de véhicule ;
- le dépôt Git ne contient aucun secret (jeton, mot de passe).

## 12. Points ouverts

- [ ] Mode d'accès aux données Renault : API officielle, Data Act ou `renault-api` (bloquant, voir H-4) ?
- [x] Durée de conservation des données de localisation : 12 mois, réglable (EF-50).
- [ ] Financement de l'hébergement si le nombre d'utilisateurs augmente ?
- [x] Base de données : SQLite pour les essais, PostgreSQL si Rétro devient public.
- [x] Framework front : React avec TypeScript et Vite.
- [x] Méthode d'authentification : passkeys uniquement (EF-40).
- [x] Récupération du compte : codes de récupération imprimables, sans e-mail (EF-48).
- [x] Passkey qui ne sait pas ouvrir des données chiffrées : tout afficher sauf les positions, et le dire (EF-49).
- [ ] Nom de domaine et sous-domaine du site ? Les passkeys, et donc la clé des positions, sont liées au domaine : le choisir avant d'inviter des testeurs.
- [x] Représentation de la voiture : l'image donnée par My Renault, sans modèle 3D (EF-30).
- [ ] Droit d'afficher cette image dans un service ouvert au public (ENF-32) ?
- [ ] Géocodage inverse (adresses) : quel service hébergé par Rétro (ENF-36) ? En attendant, aucune adresse n'est affichée.

## 13. Glossaire

| Terme | Définition |
|---|---|
| **My Renault** | Service en ligne et application de Renault auxquels le client rattache son véhicule. |
| **Connecteur Renault** | Composant de Rétro qui dialogue avec le cloud Renault. |
| **Capacités** | Données et commandes disponibles pour un véhicule donné. |
| **renault-api** | Bibliothèque Python open source (hacf-fr) d'accès aux services My Renault ; non affiliée à Renault. |
| **Data Act** | Règlement européen sur l'accès aux données générées par les produits connectés. |
| **Code de récupération** | Code à usage unique, imprimé par l'utilisateur, qui permet d'enregistrer une nouvelle passkey après la perte des précédentes. |
| **PMTiles** | Format de fond de carte en un seul fichier, servi comme un fichier statique. |
| **Passkey** | Clé de connexion sans mot de passe (norme WebAuthn), stockée sur l'appareil ou dans un gestionnaire de mots de passe et déverrouillée par empreinte, visage ou code de l'appareil. |
| **PRF** | Extension des passkeys qui donne au navigateur un secret toujours identique, propre à la passkey. Rétro s'en sert pour ouvrir la clé des positions. |
| **Gigya** | Service d'identité utilisé par My Renault pour l'authentification. |
| **Kamereon** | Plateforme cloud de Renault qui expose les données du véhicule. |
| **Relevé** | Photographie horodatée de l'état du véhicule collectée par Rétro. |
| **Trajet** | Déplacement reconstitué entre deux relevés (kilométrage en hausse et position modifiée, ou retour au point de départ). |
| **OSRM** | Moteur de calcul d'itinéraires open source basé sur OpenStreetMap. |
| **MVP** | Première version minimale utilisable. |

## 14. Références

- Documentation de `renault-api` : https://renault-api.readthedocs.io/en/latest/
- Test d'une Clio VI avec `renault-api` : https://github.com/hacf-fr/renault-api/issues/2427
- Portail développeur Renault Group : https://developer.renaultgroup.com/en/
- Renault Group Data Solutions : https://datasolutions.renaultgroup.com/
- FAQ Data Act Renault : https://www.renault.fr/faq-data-act.html
