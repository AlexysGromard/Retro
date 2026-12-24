"""Collecteur : relève l'état des véhicules à intervalle régulier (jalon J0).

    uv run python -m retro.collecteur

Lecture seule : il n'envoie jamais de commande aux véhicules. Les journaux ne
contiennent ni position ni VIN complet.
"""

import asyncio
import logging
import signal
import sqlite3
import sys
from datetime import UTC, datetime

import aiohttp
from renault_api.exceptions import EndpointNotAvailableError, NotAuthenticatedException, RenaultException
from renault_api.gigya.exceptions import GigyaException
from renault_api.kamereon.exceptions import (
    AccessDeniedException,
    ForbiddenException,
    NotSupportedException,
    ResourceNotFoundException,
)
from renault_api.renault_client import RenaultClient

from retro.base import Base, Etat
from retro.coffre import Coffre, CoffreError
from retro.reglages import Reglages

journal = logging.getLogger("retro.collecteur")

# Liste des véhicules relue une fois par jour ; un véhicule sans données
# n'est réessayé qu'à ce moment-là, pour ne pas solliciter Renault pour rien
DELAI_LISTE = 24 * 3600
# Après un accès refusé, on patiente une heure avant de réessayer
DELAI_ACCES_REFUSE = 3600
# Tant que la connexion n'est pas faite, on relit seulement le coffre : Renault n'est pas sollicité
DELAI_CONNEXION = 5

ACCES_REFUSE = (GigyaException, NotAuthenticatedException)
# Le véhicule ne fournit pas cette donnée : inutile de réessayer à chaque cycle.
# Toute autre erreur est considérée comme passagère (EF-04).
INDISPONIBLE = (
    AccessDeniedException,
    EndpointNotAvailableError,
    ForbiddenException,
    NotSupportedException,
    ResourceNotFoundException,
)
# Véhicule sans services connectés ; renault-api n'a pas d'exception dédiée
CODE_NON_CONNECTE = "lkcd-authorization.failure"


class AccesExpire(Exception):
    pass


def maintenant() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def nom(vehicule, details) -> str:
    return f"{details.get_model_label()} …{vehicule.vin[-4:]}"


def code(exc: Exception) -> str:
    return str(getattr(exc, "error_code", None) or type(exc).__name__)


def indisponible(exc: Exception) -> bool:
    return isinstance(exc, INDISPONIBLE) or CODE_NON_CONNECTE in code(exc)


async def patienter(arret: asyncio.Event, delai: float) -> None:
    try:
        await asyncio.wait_for(arret.wait(), timeout=delai)
    except TimeoutError:
        pass


def proprietaire(coffre: Coffre, acces: dict, base: Base) -> int:
    """Compte Rétro à qui vont les relevés faits avec cet accès. Jamais deviné : ils ne doivent pas aller à un autre."""
    comptes = base.utilisateurs()
    if not comptes:
        raise CoffreError("Aucun compte Rétro : créez d'abord le vôtre sur le site.")
    if "compte" not in acces and len(comptes) == 1:  # accès enregistré avant que Rétro accepte plusieurs comptes
        acces["compte"] = next(iter(comptes))
        journal.info("Accès My Renault attribué au seul compte Rétro, %s", acces["compte"])
        try:
            coffre.attribuer(acces["compte"])
        except (CoffreError, OSError) as exc:  # sans gravité : à refaire au prochain lancement
            journal.warning("Attribution non enregistrée (%s)", exc)
    if acces.get("compte") not in comptes:
        raise CoffreError(
            "L'accès My Renault enregistré n'appartient à aucun compte Rétro : refaites la connexion (python -m retro.connexion)."
        )
    return comptes[acces["compte"]]


async def attendre_acces(coffre: Coffre, base: Base, arret: asyncio.Event) -> tuple[dict, int] | None:
    """Accès enregistré par retro.connexion et compte Rétro à qui il appartient ; None si l'arrêt est demandé avant."""
    signale = None
    while not arret.is_set():
        try:
            acces = await asyncio.to_thread(coffre.lire)  # peut attendre plusieurs secondes : le site répond pendant ce temps
            return acces, proprietaire(coffre, acces, base)
        except (CoffreError, OSError, sqlite3.Error) as exc:
            # Attendre quelle que soit la panne : le site, lancé avec la collecte, s'arrêterait avec elle (ENF-11)
            raison = str(exc) if isinstance(exc, CoffreError) else f"Accès ou base illisible ({exc})."
            if raison != signale:
                signale = raison
                journal.warning("%s La collecte démarrera ensuite toute seule.", raison)
        await patienter(arret, DELAI_CONNEXION)
    return None


def ouvrir_acces(client: RenaultClient, acces: dict) -> None:
    client.session.set_login_token(acces["login_token"])
    client.session.set_device_ids(acces.get("device_ids") or {})


class Collecteur:
    def __init__(self, client: RenaultClient, base: Base, utilisateur: int) -> None:
        self.client = client
        self.base = base
        self.utilisateur = utilisateur
        self.vehicules: list = []
        self.liste_le = 0.0
        self.sans_donnees: set[str] = set()

    async def lister(self, horloge: float) -> None:
        vehicules = []
        for compte in await self.client.get_api_accounts():
            try:
                vehicules += await compte.get_api_vehicles()
            except ACCES_REFUSE:
                raise
            except RenaultException:
                continue  # compte sans véhicule
        self.vehicules, self.liste_le, self.sans_donnees = vehicules, horloge, set()
        journal.info("%d véhicule(s) sur le compte", len(vehicules))

    def enregistrer_vehicule(self, vehicule, details) -> int:
        return self.base.vehicule(
            self.utilisateur,
            vehicule.vin,
            details.get_model_label(),
            details.get_model_code(),
            details.get_energy_code(),
            maintenant(),
        )

    async def relever(self, vehicule) -> None:
        details = await vehicule.get_details()
        valeurs, erreurs = {}, []
        try:
            c = await vehicule.get_cockpit()
            valeurs |= {"kilometrage": c.totalMileage, "autonomie": c.fuelAutonomy, "carburant": c.fuelQuantity}
        except ACCES_REFUSE:
            raise
        except Exception as exc:
            erreurs.append(exc)
        try:
            p = await vehicule.get_location()
            valeurs |= {"latitude": p.gpsLatitude, "longitude": p.gpsLongitude, "position_le": p.lastUpdateTime}
        except ACCES_REFUSE:
            raise
        except Exception as exc:
            erreurs.append(exc)
        if len(erreurs) == 2:
            definitif = all(indisponible(exc) for exc in erreurs)
            if definitif:
                self.sans_donnees.add(vehicule.vin)
                self.enregistrer_vehicule(vehicule, details)  # signalé comme non connecté (EF-42)
            journal.warning(
                "%s : aucune donnée (%s), nouvel essai %s",
                nom(vehicule, details),
                ", ".join(dict.fromkeys(code(exc) for exc in erreurs)),
                "demain" if definitif else "au prochain cycle",
            )
            return
        nouveau = self.base.enregistrer(self.enregistrer_vehicule(vehicule, details), Etat(**valeurs), maintenant())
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
                except ACCES_REFUSE:
                    raise
                except Exception as exc:
                    journal.warning("Relevé impossible (%s), nouvel essai au prochain cycle", code(exc))
        except ACCES_REFUSE as exc:
            raise AccesExpire from exc


async def tourner(reglages: Reglages, arret: asyncio.Event) -> None:
    base = Base(reglages.base)
    try:
        trouve = await attendre_acces(reglages.coffre, base, arret)
        if trouve is None:
            return
        acces, utilisateur = trouve
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as web:
            client = RenaultClient(websession=web, locale=acces["locale"])
            ouvrir_acces(client, acces)
            collecteur = Collecteur(client, base, utilisateur)
            journal.info("Collecteur démarré, un relevé toutes les %d s", reglages.intervalle)
            acces_refuse = False
            while not arret.is_set():
                attente = reglages.intervalle
                if acces_refuse:
                    # renault-api a oublié le jeton refusé : on relit le coffre, mis à jour par retro.connexion
                    trouve = await attendre_acces(reglages.coffre, base, arret)
                    if trouve is None:
                        break
                    acces, collecteur.utilisateur = trouve
                    ouvrir_acces(client, acces)
                    collecteur.vehicules = []  # le nouveau compte peut avoir d'autres véhicules
                    acces_refuse = False
                try:
                    await collecteur.cycle(asyncio.get_running_loop().time())
                except AccesExpire:
                    journal.error(
                        "Accès My Renault refusé ou expiré : relancez la connexion (python -m retro.connexion). "
                        "Nouvel essai dans une heure."
                    )
                    attente = DELAI_ACCES_REFUSE
                    acces_refuse = True
                except (aiohttp.ClientError, TimeoutError) as exc:
                    journal.warning("Réseau indisponible (%s), nouvel essai au prochain cycle", type(exc).__name__)
                except RenaultException as exc:
                    journal.warning("Erreur Renault (%s), nouvel essai au prochain cycle", type(exc).__name__)
                except Exception as exc:
                    # Réponse illisible, que renault-api ne transforme pas en RenaultException, disque plein…
                    # Le site s'arrête avec la collecte : elle continue, pour que l'historique reste consultable (ENF-11)
                    journal.warning("Erreur imprévue (%s), nouvel essai au prochain cycle", type(exc).__name__)
                await patienter(arret, attente)
    finally:
        base.fermer()
        journal.info("Collecteur arrêté")


def preparer_journal() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # Au niveau DEBUG, renault-api journalise les réponses complètes (VIN, position)
    logging.getLogger("renault_api").setLevel(logging.ERROR)


def main() -> int:
    preparer_journal()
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

    asyncio.run(lancer())
    return 0


if __name__ == "__main__":
    sys.exit(main())
