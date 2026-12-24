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
import sys
import time

import aiohttp
from renault_api import gigya
from renault_api.const import CONF_GIGYA_APIKEY, CONF_GIGYA_URL
from renault_api.exceptions import NotAuthenticatedException, RenaultException
from renault_api.gigya.schemas import GigyaResponseSchema
from renault_api.helpers import get_api_keys
from renault_api.renault_client import RenaultClient

from retro.connexion import connecter

ESSAIS = 3
DUREE_ACCES = 15 * 60  # demandée par renault-api à chaque accès ouvert avec le jeton
DELAI_ESSAI = 20  # l'annulation peut mettre un moment à atteindre tous les serveurs
# Les seuls codes que renault-api traite comme une session fermée. Les autres peuvent être une panne passagère.
SESSION_FERMEE = (403005, 403013)


class NonConcluant(Exception):
    pass


async def fermer_les_sessions(web: aiohttp.ClientSession, locale: str, jeton: str) -> None:
    """Appel absent de renault-api."""
    reglages = await get_api_keys(locale, websession=web)
    await gigya.request(
        web,
        "POST",
        f"{reglages[CONF_GIGYA_URL]}/accounts.logout",
        data={"ApiKey": reglages[CONF_GIGYA_APIKEY], "login_token": jeton},
        schema=GigyaResponseSchema,
    )


async def accepte(client: RenaultClient) -> bool:
    try:
        await client.get_api_accounts()
        return True
    except NotAuthenticatedException as exc:
        code = getattr(exc.__cause__, "error_code", None)
        if code not in SESSION_FERMEE:
            raise NonConcluant(f"réponse inattendue de Renault, code {code}") from exc
        print(f"  Refusé par Renault (code {code}).")
        return False


async def essayer(locale: str, mot_de_passe: bool) -> bool:
    print("Première connexion : elle joue le rôle du jeton volé.")
    vole = (await connecter(locale))["login_token"]
    if not mot_de_passe:
        print("Seconde connexion, comme depuis un autre appareil : c'est elle qui fermera toutes les sessions.")
        autre = (await connecter(locale))["login_token"]
        if autre == vole:
            raise NonConcluant("Renault a donné deux fois le même jeton")
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as web:

        def client() -> RenaultClient:
            nouveau = RenaultClient(websession=web, locale=locale)
            nouveau.session.set_login_token(vole)
            return nouveau

        deja_ouvert, debut = client(), time.monotonic()
        if not await accepte(deja_ouvert):
            raise NonConcluant("le jeton volé est refusé avant même d'être annulé")
        if mot_de_passe:
            input("Changez votre mot de passe My Renault (« Mot de passe oublié »), puis appuyez sur Entrée. ")
        else:
            await fermer_les_sessions(web, locale, autre)
            print("Fermeture de toutes les sessions demandée à Renault.")
        annule = False
        for essai in range(ESSAIS):
            if essai:
                await asyncio.sleep(DELAI_ESSAI)
            if annule := not await accepte(client()):
                break
        print("Le jeton volé est bien annulé." if annule else "ATTENTION : le jeton volé est toujours accepté.")
        # Au-delà, cet accès s'est éteint tout seul : cela ne prouverait rien
        if annule and time.monotonic() - debut < DUREE_ACCES - 60:
            try:
                await deja_ouvert.get_api_accounts()
                print("Un accès ouvert juste avant marche encore : 15 minutes pour ceux de Rétro, peut-être plus pour un voleur.")
            except RenaultException as exc:
                print(f"Un accès ouvert juste avant n'a plus marché ({type(exc).__name__}).")
        return annule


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
