"""Vérifie qu'un accès My Renault volé peut être annulé. À lancer soi-même, avec son propre compte.

    uv run python -m outils.test_annulation                  # Rétro demande à Renault de fermer les sessions
    uv run python -m outils.test_annulation --mot-de-passe   # on change soi-même son mot de passe

Ouvre une session qui joue le rôle du jeton volé, fait fermer toutes les sessions du compte depuis une autre, puis
regarde si le jeton volé est encore accepté. Rien n'est affiché ni enregistré des jetons, et rien n'est envoyé à la
voiture.

D'après SAP, qui fournit la connexion à My Renault, les sessions sont fermées sur tous les appareils :
https://help.sap.com/docs/SAP_CUSTOMER_DATA_CLOUD/8b8d6fffe113457094a17701f63e3d6a/41376ba570b21014bbc5a10ce4041860.html
"""

import argparse
import asyncio
import getpass
import sys
import time

import aiohttp
from renault_api.exceptions import RenaultException
from renault_api.gigya.exceptions import InvalidVerificationCodeException, PendingTwoFactorAuthenticationException
from renault_api.renault_client import RenaultClient

from retro.deconnexion import NonConcluant, accepte, annule, fermer_les_sessions

DUREE_ACCES = 15 * 60  # demandée par renault-api à chaque accès ouvert avec le jeton


async def connecter(locale: str) -> str:
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as web:
        client = RenaultClient(websession=web, locale=locale)
        session = client.session
        login = input("Identifiant My Renault (e-mail) : ").strip()
        mot_de_passe = getpass.getpass("Mot de passe (non affiché) : ")
        if not login or not mot_de_passe:
            raise SystemExit("Identifiant et mot de passe obligatoires.")
        try:
            await session.login(login, mot_de_passe)
        except PendingTwoFactorAuthenticationException:
            adresses = await session.get_two_factor_auth_emails()
            if not adresses:
                raise SystemExit("Vérification en deux étapes demandée, sans adresse e-mail disponible.")
            choix = adresses[0]
            if len(adresses) > 1:
                for i, adresse in enumerate(adresses, 1):
                    print(f"  {i}. {adresse.obfuscated}")
                numero = input("Adresse pour recevoir le code (numéro) : ").strip()
                while not (numero.isdigit() and 1 <= int(numero) <= len(adresses)):
                    numero = input(f"Numéro entre 1 et {len(adresses)} : ").strip()
                choix = adresses[int(numero) - 1]
            await session.request_two_factor_auth_code(choix.id)
            print(f"Code envoyé à {choix.obfuscated}.")
            while True:
                try:
                    await session.complete_two_factor_auth(input("Code reçu par e-mail : ").strip())
                    break
                except InvalidVerificationCodeException:
                    print("Code incorrect, réessayez.")

        jeton = session.login_token
        if not jeton:
            raise SystemExit("Renault n'a pas fourni de jeton de session.")
        return jeton


async def essayer(locale: str, mot_de_passe: bool) -> bool:
    print("Première connexion : elle joue le rôle du jeton volé.")
    vole = await connecter(locale)
    if not mot_de_passe:
        print("Seconde connexion, comme depuis un autre appareil : c'est elle qui fermera toutes les sessions.")
        autre = await connecter(locale)
        if autre == vole:
            raise NonConcluant("Renault a donné deux fois le même jeton")
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as web:
        deja_ouvert, debut = RenaultClient(websession=web, locale=locale), time.monotonic()
        deja_ouvert.session.set_login_token(vole)
        if not await accepte(deja_ouvert):
            raise NonConcluant("le jeton volé est refusé avant même d'être annulé")
        if mot_de_passe:
            input("Changez votre mot de passe My Renault (« Mot de passe oublié »), puis appuyez sur Entrée. ")
        else:
            await fermer_les_sessions(web, locale, autre)
            print("Fermeture de toutes les sessions demandée à Renault.")
        refuse = await annule(web, locale, vole)
        print("Le jeton volé est bien annulé." if refuse else "ATTENTION : le jeton volé est toujours accepté.")
        # Au-delà, cet accès s'est éteint tout seul : cela ne prouverait rien
        if refuse and time.monotonic() - debut < DUREE_ACCES - 60:
            try:
                await deja_ouvert.get_api_accounts()
                print("Un accès ouvert juste avant marche encore : 15 minutes pour ceux de Rétro, peut-être plus pour un voleur.")
            except RenaultException as exc:
                print(f"Un accès ouvert juste avant n'a plus marché ({type(exc).__name__}).")
        return refuse


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    parser.add_argument("--locale", default="fr_FR", help="pays du compte My Renault (défaut : fr_FR)")
    parser.add_argument("--mot-de-passe", action="store_true", help="annuler en changeant son mot de passe My Renault")
    args = parser.parse_args()
    print("Cet essai déconnecte aussi l'application My Renault de votre téléphone, et Rétro s'il est connecté.")
    if input("Tapez « oui » pour continuer : ").strip().lower() != "oui":
        return 1
    try:
        return 0 if asyncio.run(essayer(args.locale, args.mot_de_passe)) else 1
    except NonConcluant as exc:
        print(f"Essai non concluant : {exc}.")
        return 1
    except (RenaultException, aiohttp.ClientError, TimeoutError) as exc:
        print(f"Essai interrompu : {type(exc).__name__} {getattr(exc, 'error_code', '')}")
        return 1
    except KeyboardInterrupt:
        print("\nInterrompu.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
