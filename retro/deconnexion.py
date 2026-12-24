"""Ferme toutes les sessions My Renault d'un compte, si son accès a pu être volé.

    uv run python -m retro.deconnexion

Demande à Renault d'annuler tous les jetons du compte, sur tous les appareils, puis vérifie que celui de Rétro est
refusé. Rien n'est envoyé à la voiture. L'historique est gardé.

D'après la documentation de SAP, qui fournit la connexion à My Renault ; jamais essayé avec un vrai compte :
https://help.sap.com/docs/SAP_CUSTOMER_DATA_CLOUD/8b8d6fffe113457094a17701f63e3d6a/41376ba570b21014bbc5a10ce4041860.html
"""

import asyncio
import logging
import sys

import aiohttp
from renault_api import gigya
from renault_api.const import CONF_GIGYA_APIKEY, CONF_GIGYA_URL
from renault_api.exceptions import NotAuthenticatedException, RenaultException
from renault_api.gigya.schemas import GigyaResponseSchema
from renault_api.helpers import get_api_keys
from renault_api.renault_client import RenaultClient

from retro.base import Base
from retro.coffre import CoffreError
from retro.comptes import choisir_compte
from retro.reglages import Reglages
from retro.renault import SESSION_FERMEE, code_gigya

ESSAIS = 3
DELAI_ESSAI = 20  # l'annulation peut mettre un moment à atteindre tous les serveurs
AUTRE_MOYEN = "Changez plutôt votre mot de passe My Renault, avec « Mot de passe oublié » sur leur site ou leur application."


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
        code = code_gigya(exc)
        if code not in SESSION_FERMEE:
            raise NonConcluant(f"réponse inattendue de Renault, code {code}") from exc
        return False


async def annule(web: aiohttp.ClientSession, locale: str, jeton: str) -> bool:
    """Vrai dès que Renault refuse ce jeton."""
    for essai in range(ESSAIS):
        if essai:
            await asyncio.sleep(DELAI_ESSAI)
        client = RenaultClient(websession=web, locale=locale)  # neuf : sans accès déjà ouvert avec ce jeton
        client.session.set_login_token(jeton)
        if not await accepte(client):
            return True
    return False


async def deconnecter(acces: dict) -> bool:
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as web:
        await fermer_les_sessions(web, acces["locale"], acces["login_token"])
        print("Demande envoyée à Renault, vérification en cours…")
        return await annule(web, acces["locale"], acces["login_token"])


def main() -> int:
    logging.basicConfig(level=logging.WARNING)
    reglages = Reglages.depuis_environnement()
    compte, utilisateur = choisir_compte(reglages.base)
    base = Base(reglages.base)
    trouve = next(((cle, acces) for _, u, _, cle, acces in base.connexions() if u == utilisateur), None)
    base.fermer()
    try:
        if not trouve:
            raise CoffreError(f"Aucun accès My Renault utilisable pour le compte {compte}.")
        acces = reglages.coffre.ouvrir(compte, *trouve)
    except (CoffreError, OSError) as exc:
        print(f"{exc}\nSans accès enregistré, Rétro ne peut pas fermer les sessions. {AUTRE_MOYEN}")
        return 1
    print("Toutes les sessions My Renault seront fermées, y compris dans l'application de votre téléphone.")
    if input("Tapez « oui » pour continuer : ").strip().lower() != "oui":
        print("Rien n'a été fermé.")
        return 1
    try:
        ferme = asyncio.run(deconnecter(acces))
    except NonConcluant as exc:
        print(f"Impossible de savoir si les sessions sont closes : {exc}. {AUTRE_MOYEN}")
        return 1
    except (RenaultException, aiohttp.ClientError, TimeoutError) as exc:
        print(f"Échec de la demande ({type(exc).__name__} {getattr(exc, 'error_code', '')}). {AUTRE_MOYEN}")
        return 1
    except KeyboardInterrupt:
        print("\nInterrompu.")
        return 130
    if not ferme:
        print(f"ATTENTION : Renault accepte toujours l'accès de Rétro. {AUTRE_MOYEN}")
        return 1
    print("Les sessions sont fermées : Renault refuse maintenant l'accès de Rétro.")
    print("Pour reprendre la collecte, reconnectez votre compte My Renault sur le site.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
