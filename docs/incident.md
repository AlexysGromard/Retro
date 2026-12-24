# En cas de fuite

À suivre si des données, un accès ou le serveur ont pu être volés. **Dans le doute, couper d'abord** : rien n'est perdu,
chacun pourra se reconnecter. Sans Docker, remplacer `docker compose exec collecteur` par `uv run`.

## 1. Couper

```sh
docker compose stop site                                    # plus personne n'entre
docker compose exec collecteur python -m retro.urgence      # arrête les relevés, déconnecte tout le monde
docker compose logs -f collecteur                           # attendre « Sessions My Renault fermées » pour chaque compte
docker compose stop collecteur
```

`retro.urgence` demande à Renault de fermer les sessions de tous les comptes, voleur compris. D'après la documentation de
SAP, tous les appareils sont déconnectés ; **cela n'a pas été vérifié avec un vrai compte.** L'étape 3 est donc nécessaire.

Si les messages disent « non fermées », Renault ne répond pas : ne pas attendre, passer à l'étape 3 et laisser tourner le
collecteur, qui réessaie pendant 24 heures. Il ne relève plus rien.

Si le serveur lui-même est piraté, ne rien y lancer : le débrancher du réseau depuis le site de l'hébergeur, garder une
copie de son disque, et passer à l'étape 3.

## 2. Comprendre

Noter au fur et à mesure : ce qui s'est passé, quand, comment on l'a su, quelles données et combien de personnes.
[securite.md](securite.md#ce-quobtient-un-voleur) dit ce que chaque vol permet.

Copier les messages avant de relancer Rétro, car ils sont limités en taille :
`docker compose logs > messages.txt`. Ce fichier contient des données personnelles : ne pas le publier.

## 3. Prévenir les testeurs

Rétro n'a pas leur adresse : **garder leurs contacts ailleurs que sur le serveur.** Leur écrire si leur accès My Renault ou
leur site a pu être touché, sans attendre d'avoir tout compris.

> Bonjour,
>
> Le [date], quelqu'un a pu accéder à [données] de Rétro. J'ai arrêté les relevés et demandé à Renault de fermer votre
> session.
>
> Faites-le maintenant : dans l'application My Renault, choisissez « Mot de passe oublié » et prenez un nouveau mot de passe.
> Cela ferme les accès qui resteraient ouverts.
>
> Risque pour vous : [par exemple : votre position actuelle a pu être vue jusqu'à cette heure]. L'historique de vos trajets
> [est resté illisible / a pu être lu].
>
> Je vous préviens quand Rétro rouvre. Pour toute question : [contact].

## 4. Prévenir la CNIL

Dans les **72 heures** après avoir découvert la fuite, sauf si elle ne présente aucun risque pour les personnes :
[notifier une violation](https://www.cnil.fr/fr/notifier-une-violation-de-donnees-personnelles). Une position ou un accès à
une voiture en présente un. On peut envoyer ce que l'on sait, puis compléter. Garder les notes de l'étape 2 dans tous les cas.

## 5. Réparer et rouvrir

1. Corriger la cause. Si le serveur a été piraté, repartir d'un serveur neuf et changer ses mots de passe et clés SSH.
2. Changer la clé des accès : `docker compose run --rm --no-deps collecteur python -m retro.cle`.
3. **Si le voleur a pu modifier la base, ne pas la réutiliser** : il a pu y mettre sa propre clé, sa passkey ou son code,
   et lirait les positions suivantes. Repartir d'une sauvegarde faite avant l'attaque, ou d'une base vide.
   Après une restauration, relancer `retro.urgence` de la même façon : les anciennes connexions y sont revenues.
4. Relancer avec `docker compose up -d`, et demander à chacun de :
   - se connecter à Rétro et vérifier la liste de ses passkeys dans « Mon compte » ;
   - remplacer ses codes de récupération ;
   - se reconnecter à My Renault.

La clé des positions ne se change pas. Si une passkey ou un code a été volé **avec** une copie de la base, l'historique de ce
compte est lisible : le supprimer et en créer un autre protège la suite.

## Un seul compte touché

Son propriétaire se débrouille seul : supprimer la passkey perdue et remplacer ses codes dans « Mon compte », puis
« Déconnecter My Renault » en cochant la fermeture des sessions. S'il n'a plus accès à Rétro :
`docker compose exec collecteur python -m retro.deconnexion`.
