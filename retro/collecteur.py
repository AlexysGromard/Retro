"""Collecteur : relève l'état des véhicules à intervalle régulier (jalon J0).

    uv run python -m retro.collecteur

Lecture seule : il n'envoie jamais de commande aux véhicules. Les journaux ne
contiennent ni position ni VIN complet.
"""

import asyncio
import logging
import signal
import sys
from datetime import UTC, datetime

import aiohttp
from renault_api.exceptions import NotAuthenticatedException, RenaultException
from renault_api.gigya.exceptions import GigyaException
from renault_api.renault_client import RenaultClient

from retro import coffre
from retro.base import Base, Etat
from retro.reglages import Reglages

journal = logging.getLogger("retro.collecteur")

# Liste des véhicules relue une fois par jour ; un véhicule sans données
# n'est réessayé qu'à ce moment-là, pour ne pas solliciter Renault pour rien
DELAI_LISTE = 24 * 3600
# Après un accès refusé, on patiente une heure avant de réessayer
DELAI_ACCES_REFUSE = 3600


class AccesExpire(Exception):
    pass


def maintenant() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def nom(vehicule, details) -> str:
    return f"{details.get_model_label()} …{vehicule.vin[-4:]}"


class Collecteur:
    def __init__(self, client: RenaultClient, base: Base) -> None:
        self.client = client
        self.base = base
        self.vehicules: list = []
        self.liste_le = 0.0
        self.sans_donnees: set[str] = set()

    async def lister(self, horloge: float) -> None:
        vehicules = []
        for compte in await self.client.get_api_accounts():
            try:
                vehicules += await compte.get_api_vehicles()
            except RenaultException:
                continue  # compte sans véhicule
        self.vehicules, self.liste_le, self.sans_donnees = vehicules, horloge, set()
        journal.info("%d véhicule(s) sur le compte", len(vehicules))

    async def relever(self, vehicule) -> None:
        details = await vehicule.get_details()
        valeurs, erreurs = {}, []
        try:
            c = await vehicule.get_cockpit()
            valeurs |= {"kilometrage": c.totalMileage, "autonomie": c.fuelAutonomy, "carburant": c.fuelQuantity}
        except RenaultException as exc:
            erreurs.append(exc)
        try:
            p = await vehicule.get_location()
            valeurs |= {"latitude": p.gpsLatitude, "longitude": p.gpsLongitude, "position_le": p.lastUpdateTime}
        except RenaultException as exc:
            erreurs.append(exc)
        if len(erreurs) == 2:
            # Aucune donnée : véhicule sans services connectés ou panne côté Renault
            self.sans_donnees.add(vehicule.vin)
            journal.warning(
                "%s : aucune donnée (%s), nouvel essai demain",
                nom(vehicule, details),
                getattr(erreurs[0], "error_code", type(erreurs[0]).__name__),
            )
            return
        quand = maintenant()
        identifiant = self.base.vehicule(
            vehicule.vin, details.get_model_label(), details.get_model_code(), details.get_energy_code(), quand
        )
        nouveau = self.base.enregistrer(identifiant, Etat(**valeurs), quand)
        journal.info("%s : %s", nom(vehicule, details), "nouveau relevé" if nouveau else "inchangé")

    async def cycle(self, horloge: float) -> None:
        try:
            if not self.vehicules or horloge - self.liste_le >= DELAI_LISTE:
                await self.lister(horloge)
            for vehicule in self.vehicules:
                if vehicule.vin in self.sans_donnees:
                    continue
                try:
                    await self.relever(vehicule)
                except RenaultException as exc:
                    if isinstance(exc, (GigyaException, NotAuthenticatedException)):
                        raise
                    journal.warning("Relevé impossible : %s", type(exc).__name__)
        except (GigyaException, NotAuthenticatedException) as exc:
            raise AccesExpire from exc


async def tourner(reglages: Reglages, arret: asyncio.Event) -> None:
    acces = coffre.lire(reglages.coffre)
    base = Base(reglages.base)
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as web:
            client = RenaultClient(websession=web, locale=acces["locale"])
            client.session.set_login_token(acces["login_token"])
            client.session.set_device_ids(acces.get("device_ids") or {})
            collecteur = Collecteur(client, base)
            journal.info("Collecteur démarré, un relevé toutes les %d s", reglages.intervalle)
            while not arret.is_set():
                attente = reglages.intervalle
                try:
                    await collecteur.cycle(asyncio.get_running_loop().time())
                except AccesExpire:
                    journal.error(
                        "Accès My Renault refusé ou expiré : relancez la connexion (python -m retro.connexion). "
                        "Nouvel essai dans une heure."
                    )
                    attente = DELAI_ACCES_REFUSE
                except (aiohttp.ClientError, TimeoutError) as exc:
                    journal.warning("Réseau indisponible (%s), nouvel essai au prochain cycle", type(exc).__name__)
                except RenaultException as exc:
                    journal.warning("Erreur Renault (%s), nouvel essai au prochain cycle", type(exc).__name__)
                try:
                    await asyncio.wait_for(arret.wait(), timeout=attente)
                except TimeoutError:
                    pass
    finally:
        base.fermer()
        journal.info("Collecteur arrêté")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # Au niveau DEBUG, renault-api journalise les réponses complètes (VIN, position)
    logging.getLogger("renault_api").setLevel(logging.ERROR)
    try:
        reglages = Reglages.depuis_environnement()
    except ValueError as exc:
        journal.error("%s", exc)
        return 1

    async def lancer() -> None:
        arret = asyncio.Event()
        boucle = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            boucle.add_signal_handler(sig, arret.set)
        await tourner(reglages, arret)

    try:
        asyncio.run(lancer())
    except coffre.CoffreError as exc:
        journal.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
