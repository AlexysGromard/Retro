"""Vérifie qu'un accès My Renault volé peut être annulé. À lancer soi-même, avec son propre compte.

    uv run python -m outils.test_annulation                  # Rétro demande à Renault de fermer les sessions
    uv run python -m outils.test_annulation --mot-de-passe   # on change soi-même son mot de passe

Demande un jeton neuf à Renault, le fait annuler, puis regarde s'il est encore accepté. Le jeton n'est ni affiché
ni enregistré, et rien n'est envoyé à la voiture.

D'après SAP, qui fournit la connexion à My Renault, toutes les sessions du compte sont fermées :
https://help.sap.com/docs/SAP_CUSTOMER_DATA_CLOUD/8b8d6fffe113457094a17701f63e3d6a/41376ba570b21014bbc5a10ce4041860.html
"""

import argparse
import asyncio
import sys

import aiohttp
from renault_api import gigya
from renault_api.const import CONF_GIGYA_APIKEY, CONF_GIGYA_URL
from renault_api.exceptions import NotAuthenticatedException, RenaultException
from renault_api.gigya.schemas import GigyaResponseSchema
from renault_api.helpers import get_api_keys
from renault_api.renault_client import RenaultClient

from retro.connexion import connecter

ESSAIS = 3
DELAI_ESSAI = 20  # l'annulation peut mettre un moment à atteindre tous les serveurs


async def annuler(web: aiohttp.ClientSession, locale: str, jeton: str) -> None:
    """Appel absent de renault-api : ferme toutes les sessions du compte à qui appartient ce jeton."""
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
        print(f"  Refusé par Renault (code {getattr(exc.__cause__, 'error_code', 'inconnu')}).")
        return False


async def essayer(locale: str, mot_de_passe: bool) -> bool:
    jeton = (await connecter(locale))["login_token"]
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as web:

        def client() -> RenaultClient:
            nouveau = RenaultClient(websession=web, locale=locale)
            nouveau.session.set_login_token(jeton)
            return nouveau

        deja_ouvert = client()
        if not await accepte(deja_ouvert):
            raise SystemExit("Le jeton neuf est déjà refusé : l'essai ne prouve rien.")
        if mot_de_passe:
            input("Changez votre mot de passe My Renault (« Mot de passe oublié »), puis appuyez sur Entrée. ")
        else:
            await annuler(web, locale, jeton)
            print("Annulation demandée à Renault.")
        annule = False
        for essai in range(ESSAIS):
            if essai:
                await asyncio.sleep(DELAI_ESSAI)
            if annule := not await accepte(client()):
                break
        print("Le jeton est bien annulé." if annule else "ATTENTION : le jeton est toujours accepté.")
        if annule:
            try:
                await deja_ouvert.get_api_accounts()
                print("Un accès ouvert juste avant marche encore, jusqu'à la fin de sa durée (15 minutes pour ceux de Rétro).")
            except RenaultException:
                print("Un accès ouvert juste avant est refusé lui aussi.")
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
    except (RenaultException, aiohttp.ClientError, TimeoutError) as exc:
        print(f"Essai interrompu : {type(exc).__name__} {getattr(exc, 'error_code', '')}")
        return 1
    except KeyboardInterrupt:
        print("\nInterrompu.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
