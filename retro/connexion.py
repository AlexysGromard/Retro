"""Connexion initiale à My Renault, à faire une seule fois.

    uv run python -m retro.connexion

Demande l'identifiant et le mot de passe, puis enregistre seulement le jeton de
session Renault, chiffré, dans secrets/renault.json par défaut (retro/coffre.py).
Le mot de passe n'est jamais écrit. Le compte Rétro doit déjà exister : les
voitures ne seront visibles que par lui. Relancer cette commande si le collecteur
signale que l'accès a expiré.
"""

import argparse
import asyncio
import getpass
import logging
import sys
from datetime import UTC, datetime

import aiohttp
from renault_api.exceptions import RenaultException
from renault_api.gigya.exceptions import (
    InvalidCredentialsException,
    InvalidVerificationCodeException,
    PendingTwoFactorAuthenticationException,
)
from renault_api.renault_client import RenaultClient

from retro.coffre import Coffre, CoffreError
from retro.comptes import choisir_compte
from retro.reglages import Reglages


async def connecter(locale: str) -> dict:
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
        # Vérifie que le jeton donne bien accès aux véhicules avant de l'enregistrer
        nombre = 0
        for compte in await client.get_api_accounts():
            try:
                nombre += len(await compte.get_api_vehicles())
            except RenaultException:
                continue
        print(f"Connexion réussie : {nombre} véhicule(s) sur ce compte.")
        return {
            "locale": locale,
            "login_token": jeton,
            "device_ids": session.device_ids,
            "cree_le": datetime.now(UTC).isoformat(timespec="seconds"),
        }


def remplacable(coffre: Coffre, compte: str) -> bool:
    """Un seul accès est gardé : demande avant de remplacer celui d'un autre compte Rétro."""
    if not coffre.chemin.exists():
        return True
    try:
        actuel = coffre.lire().get("compte", compte)
    except CoffreError as exc:
        print(exc)
        print("Cet accès appartient peut-être à un autre compte Rétro. Continuer le remplace définitivement.")
    else:
        if actuel == compte:
            return True
        print(f"Rétro relève déjà les voitures du compte {actuel}, et ne garde qu'un accès : continuer remplace le sien.")
        print("Son historique est gardé. Relancez ensuite Rétro pour passer d'un compte à l'autre.")
    return input("Tapez « oui » pour continuer : ").strip().lower() == "oui"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0], allow_abbrev=False)
    parser.add_argument("--locale", default="fr_FR", help="pays du compte My Renault (défaut : fr_FR)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)
    reglages = Reglages.depuis_environnement()
    coffre = reglages.coffre
    compte, _ = choisir_compte(reglages.base)
    try:
        print("Préparation de l'enregistrement chiffré…")  # une dizaine de secondes la première fois, sur Mac
        coffre.preparer()  # avant de demander le mot de passe
        if not remplacable(coffre, compte):
            print("L'accès enregistré n'a pas changé.")
            return 1
    except OSError as exc:
        print(f"L'accès ne pourrait pas être chiffré. {exc}")
        return 1
    try:
        contenu = asyncio.run(connecter(args.locale))
    except InvalidCredentialsException:
        print("Identifiant ou mot de passe incorrect.")
        return 1
    except (RenaultException, aiohttp.ClientError, TimeoutError) as exc:
        print(f"Échec de la connexion : {type(exc).__name__}")
        return 1
    except KeyboardInterrupt:
        print("\nInterrompu.")
        return 130
    coffre.ecrire(contenu | {"compte": compte})
    print(f"Accès enregistré dans {coffre.chemin}, chiffré et sans le mot de passe. Sa clé est à part, dans {coffre.cles}.")
    print(f"Seul le compte {compte} verra ces voitures.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
