# Données personnelles

Ce document note ce que Rétro fait des données de ses utilisateurs et pourquoi. Il vaut pour les essais avec quelques
testeurs, et sera revu avant une ouverture au public (ticket #32). La page « Vos données et mentions légales » du site en
donne une version courte : les modifier ensemble.

Ce n'est pas l'avis d'un juriste.

## Qui en répond

La personne qui met Rétro en ligne. Son nom, une adresse e-mail créée pour Rétro et l'hébergeur sont des réglages du
serveur (`RETRO_RESPONSABLE`, `RETRO_CONTACT`, `RETRO_HEBERGEUR`). Ils ne sont pas écrits dans le dépôt, qui est public.

## But et base légale

| Personnes | But | Base légale |
|---|---|---|
| Utilisateur | Lui montrer la position, les trajets et le kilométrage de ses voitures | Exécution du service qu'il demande (RGPD, article 6.1.b) |
| Autres conducteurs de sa voiture | Le même : Rétro ne sait pas qui conduit | Intérêt légitime de l'utilisateur à suivre sa propre voiture (article 6.1.f), à condition de les prévenir |

Aucun autre usage : ni publicité, ni traceur, ni revente. La personne qui administre Rétro peut seulement en compter les comptes,
ceux utilisés récemment, les voitures suivies et les accès à reconnecter (`python -m retro.statistiques`). Ces totaux sont
calculés à la demande, à partir de ce que Rétro garde déjà. Base légale : intérêt légitime à savoir si le service fonctionne
(article 6.1.f), à confirmer avant l'ouverture au public (#32).

La CNIL juge la dernière position généralement suffisante, et demande de justifier un historique. Ici, l'historique des
trajets est le service lui-même : sans lui, Rétro ne ferait que répéter l'application My Renault.

## Ce qui est gardé

| Donnée | Pourquoi | Durée |
|---|---|---|
| Positions chiffrées, dates des relevés, carburant, autonomie | Carte, trajets, état de la voiture | 12 mois par défaut ; 1, 3, 6, 12 ou 24 au choix |
| Dernière position reçue, en mémoire seulement | Savoir si la voiture a bougé | Jusqu'à l'arrêt du suivi, la déconnexion, la suppression du compte ou un redémarrage |
| Pleins corrigés par l'utilisateur : station, litres et montant, chiffrés par son navigateur | Budget du carburant | Comme les relevés |
| Commandes envoyées à la voiture : phares ou klaxon, date et résultat | Limiter à une par minute, dire si elle est partie, ne plus proposer celle que la voiture refuse | Comme les relevés |
| Kilométrage | Graphique | Tous les relevés pendant la même durée, puis un par jour jusqu'à la suppression du compte |
| Numéro de série, modèle, énergie, carburant choisi, image | Reconnaître et montrer la voiture | Jusqu'à la suppression du compte |
| Accès My Renault et empreinte de son adresse e-mail, chiffrés | Relever la voiture | Jusqu'à la déconnexion ; environ 24 heures de plus pour faire fermer les sessions, si Renault ne répond pas |
| Identifiant tiré au hasard, clés publiques, noms et dates des passkeys, empreintes des codes, date du dernier code utilisé, clé des positions fermée | Se connecter | Jusqu'à la suppression du compte |
| Sessions | Rester connecté | 7 jours sans visite, 30 jours au maximum |
| Zones de carte regardées | Fournir la carte | Jamais enregistrées |
| Adresse IP, en mémoire seulement | Freiner les robots : codes de récupération et demandes de passkey | Moins d'une demi-heure |

Ne sont jamais enregistrés : le mot de passe My Renault, le nom, l'adresse e-mail et le conducteur.

Les messages de Rétro donnent le numéro du compte Rétro, parfois son identifiant, le modèle, les quatre derniers caractères
du numéro de série, l'heure des relevés et celle des commandes qui échouent. Ils ne disent ni où est la voiture, ni si elle a bougé. Avec Docker, ils sont limités à 15 Mo par service.

## Pourquoi 12 mois

- Une année permet de comparer les saisons et de retrouver un trajet ancien. Au-delà, seul le kilométrage reste utile.
- La durée se choisit dans « Mon compte », entre 1 et 24 mois. Aucun choix ne permet de tout garder sans limite.
- L'effacement est automatique, au lancement puis toutes les 10 minutes. Raccourcir la durée efface aussitôt.
- La limite se compte depuis la dernière fois où l'état a été vu : une voiture garée depuis un an garde sa position,
  tant que Renault la transmet.
- L'effacement se fie à l'heure du serveur : une horloge avancée par erreur effacerait trop. La garder réglée automatiquement.
- Le kilométrage gardé ensuite est le dernier de chaque jour (UTC), sans heure : elle dirait encore quand la voiture
  est partie et arrivée.

## Qui les voit

- **L'utilisateur**, et lui seul pour les positions enregistrées (ENF-09) et les pleins qu'il a corrigés.
- **La personne qui administre Rétro** peut lire le reste : numéro de série, dates, kilométrage, carburant, commandes, image, noms
  des passkeys. Le serveur voit aussi chaque position au moment où il la reçoit, avant de la chiffrer. Avec la base et le dossier
  des clés, cette personne pourrait utiliser l'accès My Renault et demander la position actuelle. La page le dit.
- **L'hébergeur** stocke le tout. Le choisir dans l'Union européenne (ticket #26).
- **Renault** est la source des données, et reçoit les demandes de Rétro, dont l'appel de phares et le klaxon.
- **Le service public des prix des carburants** reçoit une demande pour toute la France, sans rien sur les utilisateurs.

Aucun tiers n'est contacté par le navigateur (ENF-36). Les seuls cookies servent à la connexion : pas de bandeau à afficher.
L'appareil garde aussi la clé des positions, jusqu'à la déconnexion, et une page « Rétro ne répond pas » sans rien de personnel.

## Voiture partagée

Rétro ne peut pas joindre les autres conducteurs. Il demande donc à l'utilisateur de les prévenir, avant la connexion à My
Renault, au moment de choisir les voitures et sur la page d'information. Un conducteur peut écrire à l'adresse de contact.
Suivre quelqu'un à son insu est interdit par les conditions d'utilisation.

## Droits

| Droit | Comment |
|---|---|
| Accès | Sur le site ; pour le reste, par e-mail |
| Récupération des données | Relevés et trajets : « Télécharger mes données », dans « Mon compte », en CSV ou en JSON. Le navigateur crée les fichiers, car lui seul ouvre les positions. Compte et commandes : par e-mail. Pleins corrigés : sur le site seulement, car Rétro ne sait pas les ouvrir. |
| Effacement | Réduire la durée ou supprimer son compte |
| Opposition, limitation | Décocher la voiture, déconnecter My Renault, ou par e-mail |
| Rectification | Par e-mail ; les relevés viennent de Renault |

Répondre sous un mois. Rétro ne connaît ni le nom ni l'e-mail de ses utilisateurs : pour vérifier une demande, demander
l'identifiant `retro-…` et une preuve que la personne ouvre bien ce compte. Ne jamais envoyer de données sans cette preuve.

## Analyse d'impact

**Décision : pas nécessaire pour quelques testeurs. À refaire avant une ouverture au public.**

La CNIL la demande quand un traitement remplit au moins deux critères de risque. La localisation en remplit un : ce sont
des données hautement personnelles. Selon sa recommandation, une collecte à grande échelle ou un croisement avec d'autres
données suffit alors à la rendre nécessaire. Pendant les essais :

- **Grande échelle : non.** Quelques personnes, qui se connaissent.
- **Croisement avec d'autres données : limité.** Tout vient d'un seul compte My Renault, sauf les prix publics des stations. Le
  navigateur les rapproche de la position des arrêts pour estimer les pleins : le serveur n'apprend ni la station ni le prix.
- **Usage innovant : non.** Les constructeurs montrent déjà la position d'une voiture à son propriétaire.
- **Personnes vulnérables, surveillance, décision automatique : non.** Un conducteur non prévenu serait toutefois surveillé,
  d'où les rappels.

Le nombre de comptes n'est pas limité par Rétro : ne pas donner l'adresse du site au-delà des testeurs avant cette analyse.

## En cas de fuite

Suivre [incident.md](incident.md) : tout couper, prévenir les testeurs, et la CNIL dans les 72 heures. Rétro n'a pas l'adresse
des testeurs : garder leurs contacts à part.

## Reste à faire

- Avant les testeurs (#26) : remplir les trois réglages, choisir l'hébergeur, limiter les journaux du serveur web, qui
  notent d'habitude les adresses IP, et garder les sauvegardes 30 jours au maximum (ENF-13).
- Avant le public (#32) : analyse d'impact, conditions complètes, et suppression des comptes inutilisés, qui gardent
  aujourd'hui leur kilométrage sans limite.

## Sources

- [Recommandation de la CNIL sur la localisation des véhicules connectés](https://cnil.fr/sites/default/files/2026-06/recommandation_utilisation_de_donnees_de_localisation.pdf), juin 2026 : parties 3.4 à 3.7 et 3.10
- [RGPD, chapitre III : information et droits des personnes](https://www.cnil.fr/fr/reglement-europeen-protection-donnees/chapitre3)
- [Mentions obligatoires sur un site](https://entreprendre.service-public.gouv.fr/vosdroits/F37351)
