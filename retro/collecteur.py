"""Collecteur : relève l'état des véhicules à intervalle régulier, pour chaque compte connecté à My Renault.

    uv run python -m retro.collecteur

Il n'envoie aux véhicules que l'appel de phares et le klaxon, et seulement quand leur propriétaire vient de le demander
sur le site (retro/commandes.py). Les journaux ne contiennent ni position ni VIN complet.
"""

import asyncio
import logging
import signal
import sqlite3
import sys
import time
from datetime import UTC, datetime

import aiohttp
from renault_api.exceptions import EndpointNotAvailableError, NotAuthenticatedException, RenaultException
from renault_api.gigya.exceptions import GigyaException
from renault_api.kamereon.exceptions import (
    AccessDeniedException,
    ForbiddenException,
    InsufficientBatteryLevelException,
    InvalidInputException,
    NotSupportedException,
    PrivacyModeOnException,
    QuotaLimitException,
    ResourceNotFoundException,
    UnauthorizedException,
)
from renault_api.renault_client import RenaultClient

from retro import commandes, image
from retro.base import Base, Etat
from retro.coffre import Coffre, CoffreError
from retro.prix import dossier_des_prix, suivre_les_prix
from retro.reglages import Reglages
from retro.renault import A_VALIDER, SESSION_FERMEE, code_gigya, fermer_les_sessions, resumer

journal = logging.getLogger("retro.collecteur")

# Liste des véhicules relue une fois par jour ; un véhicule sans données
# n'est réessayé qu'à ce moment-là, pour ne pas solliciter Renault pour rien
DELAI_LISTE = 24 * 3600
# La base est relue souvent pour réagir vite à une connexion ou à un choix. Renault n'est pas sollicité pour autant.
DELAI_BASE = 5
# Une personne attend devant sa voiture
DELAI_COMMANDES = 1
# Entre les comptes, au lancement : leurs relevés restent ensuite décalés (ENF-10)
DECALAGE = 30
# Après une panne ou un refus, l'attente double à chaque fois
PREMIERE_PAUSE, PAUSE_MAXIMALE = 60, 3600
# Renault limite les appels de chaque utilisateur, à un niveau inconnu, partagé avec son application.
# Les projets comparables estiment cette limite à 60 par heure : https://github.com/home-assistant/core/pull/142964
APPELS_PAR_HEURE = 40
APPELS_PAR_RELEVE = 2
# Accès retirés du site : si Renault ne répond pas, demander à nouveau de les annuler, puis les effacer quand même
PAUSE_FERMETURE, DUREE_FERMETURE = 600, 24 * 3600
# Voitures essayées en une fois : un compte professionnel peut en avoir beaucoup
ESSAIS_MAXIMUM = 10

# Concernent tout le compte, et pas seulement le véhicule lu
POUR_TOUT_LE_COMPTE = (GigyaException, NotAuthenticatedException, QuotaLimitException)
# Le véhicule ne fournit pas cette donnée : inutile de réessayer à chaque cycle.
# Toute autre erreur est considérée comme passagère (EF-04).
INDISPONIBLE = (
    AccessDeniedException,
    EndpointNotAvailableError,
    ForbiddenException,
    NotSupportedException,
    ResourceNotFoundException,
)
# Renault a refusé la commande sans la transmettre. Toute autre erreur laisse un doute : une panne entre Renault et la voiture,
# par exemple, peut arriver après l'envoi.
REFUSEE = (
    InsufficientBatteryLevelException,
    InvalidInputException,
    PrivacyModeOnException,
    QuotaLimitException,
    UnauthorizedException,
)
# Véhicule sans services connectés ; renault-api n'a pas d'exception dédiée
CODE_NON_CONNECTE = "lkcd-authorization.failure"


def maintenant() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def nom(vehicule, details) -> str:
    return f"{details.get_model_label()} …{vehicule.vin[-4:]}"


def indisponible(exc: Exception) -> bool:
    return isinstance(exc, INDISPONIBLE) or CODE_NON_CONNECTE in resumer(exc)


def resultat_apres(exc: Exception) -> commandes.Resultat:
    """Ce que l'on sait d'une commande quand l'envoi a échoué. Dans le doute, la voiture l'a peut-être reçue."""
    if indisponible(exc):
        return "indisponible"
    if isinstance(exc, REFUSEE):
        return "refusee"
    # La connexion à Renault n'a pas pu s'ouvrir, ou il a fermé l'accès : rien n'est parti
    if isinstance(exc, (aiohttp.ClientConnectorError, GigyaException, NotAuthenticatedException)):
        return "non_envoyee"
    return "sans_reponse"


class Collecteur:
    """Relève les voitures choisies par un compte Rétro, avec un accès My Renault."""

    def __init__(self, client: RenaultClient, base: Base, utilisateur: int, connexion: int = 0, intervalle: int = 600) -> None:
        self.client, self.base, self.intervalle = client, base, intervalle
        self.utilisateur, self.connexion = utilisateur, connexion
        self.vehicules: dict = {}  # par VIN
        self.prochaine_liste = 0.0
        self.prochains: dict[str, float] = {}  # par VIN. Gardé si la voiture est décochée puis recochée.
        self.sans_donnees: set[str] = set()
        self.essayees: set[str] = set()  # depuis la dernière liste terminée
        self.illustrees: set[str] = set()  # image déjà cherchée depuis cette liste

    async def lister(self) -> bool:
        """Cherche les voitures du compte. Renvoie False s'il faut recommencer bientôt."""
        vehicules, echec = {}, None
        for compte in await self.client.get_api_accounts():
            try:
                vehicules |= {v.vin: v for v in await compte.get_api_vehicles()}
            except POUR_TOUT_LE_COMPTE:
                raise
            except Exception as exc:
                echec = echec if indisponible(exc) else exc  # une personne peut avoir un compte vide à côté du bon
        if echec and not vehicules:
            raise echec  # ne pas annoncer « aucune voiture » pour une panne
        panne = None
        for vehicule in vehicules.values():
            try:
                details = await vehicule.get_details()
            except POUR_TOUT_LE_COMPTE:
                raise
            except Exception as exc:
                panne = exc
                journal.warning("Voiture illisible (%s), nouvel essai dans une heure", resumer(exc))
                continue
            if not self.base.existe(self.connexion):
                return True  # l'utilisateur est parti pendant la recherche : ne plus rien lire ni écrire
            self.enregistrer_vehicule(vehicule, details, suivi=None)
        if not self.base.existe(self.connexion):
            return True
        connues = self.base.vehicules(self.utilisateur)
        if panne and not connues.keys() & vehicules.keys():
            raise panne
        self.base.noter_presence(self.utilisateur, set(vehicules), complete=not echec)
        # Les services connectés ont pu être activés depuis. Celles qui sont suivies seront relevées de toute façon.
        a_essayer = [
            vin for vin, (_, suivi, transmet) in connues.items()
            if vin in vehicules and vin not in self.essayees and not suivi and not transmet
        ]
        for vin in sorted(a_essayer, key=lambda vin: connues[vin][2] is not None)[:ESSAIS_MAXIMUM]:
            await self.essayer(vehicules[vin], connues[vin][0])
            if not self.base.existe(self.connexion):
                return True
            self.essayees.add(vin)  # après un quota dépassé, on continue avec les suivantes
        self.vehicules, self.sans_donnees, self.essayees, self.illustrees = vehicules, set(), set(), set()
        self.base.noter_liste(self.connexion, maintenant())
        journal.info("Compte %d : %d véhicule(s) chez Renault", self.utilisateur, len(vehicules))
        return not echec and not panne

    async def essayer(self, vehicule, numero: int) -> None:
        """Regarde si la voiture fournit des données, sans en garder aucune : son propriétaire ne l'a pas encore choisie."""
        transmet = False
        for lire in (vehicule.get_cockpit, vehicule.get_location):
            try:
                await lire()
                transmet = True
            except POUR_TOUT_LE_COMPTE:
                raise
            except Exception as exc:
                if not indisponible(exc):
                    return  # panne passagère : on ne sait pas
            # Après un départ, la voiture est effacée et son numéro peut être repris par celle d'un autre compte
            if not self.base.existe(self.connexion):
                return
            if transmet:
                break
        self.base.noter_transmet(numero, transmet)

    def enregistrer_vehicule(self, vehicule, details, suivi: bool | None = True) -> int:
        return self.base.vehicule(
            self.utilisateur,
            vehicule.vin,
            details.get_model_label(),
            details.get_model_code(),
            details.get_energy_code(),
            maintenant(),
            suivi,
        )

    async def relever(self, vehicule) -> None:
        details = await vehicule.get_details()
        valeurs, erreurs = {}, []
        try:
            c = await vehicule.get_cockpit()
            valeurs |= {"kilometrage": c.totalMileage, "autonomie": c.fuelAutonomy, "carburant": c.fuelQuantity}
        except POUR_TOUT_LE_COMPTE:
            raise
        except Exception as exc:
            erreurs.append(exc)
        try:
            p = await vehicule.get_location()
            valeurs |= {"latitude": p.gpsLatitude, "longitude": p.gpsLongitude, "position_le": p.lastUpdateTime}
        except POUR_TOUT_LE_COMPTE:
            raise
        except Exception as exc:
            erreurs.append(exc)
        if not self.base.a_relever(self.connexion, vehicule.vin):
            return  # décochée, ou compte déconnecté, pendant la lecture
        numero = self.enregistrer_vehicule(vehicule, details)
        if len(erreurs) == 2:
            definitif = all(indisponible(exc) for exc in erreurs)
            if definitif:
                self.sans_donnees.add(vehicule.vin)
                self.base.noter_transmet(numero, False)  # signalé comme non connecté (EF-42)
            journal.warning(
                "%s : aucune donnée (%s), nouvel essai %s",
                nom(vehicule, details),
                ", ".join(dict.fromkeys(resumer(exc) for exc in erreurs)),
                "demain" if definitif else "au prochain cycle",
            )
            await self.illustrer(vehicule, details, numero)
            return
        self.base.enregistrer(numero, Etat(**valeurs), maintenant())
        self.base.noter_transmet(numero, True)
        # Sans dire si la voiture a bougé : ces messages ne s'effacent pas avec ses trajets (ENF-34)
        journal.info("%s : relevé fait", nom(vehicule, details))
        await self.illustrer(vehicule, details, numero)

    async def illustrer(self, vehicule, details, numero: int) -> None:
        """Enregistre l'image de la voiture si elle est nouvelle. Une panne laisse la précédente, et ne gêne pas les relevés."""
        if vehicule.vin in self.illustrees:
            return
        self.illustrees.add(vehicule.vin)
        try:
            try:
                adresse = details.get_picture()
            except Exception:  # renault-api ne prévoit pas l'absence d'image
                adresse = None
            if not adresse:
                journal.info("%s : My Renault ne donne pas d'image", nom(vehicule, details))
            elif adresse != self.base.adresse_image(numero):
                contenu = await image.telecharger(adresse)
                if self.base.a_relever(self.connexion, vehicule.vin):  # peut avoir changé pendant le téléchargement
                    self.base.enregistrer_image(numero, adresse, contenu)
        except Exception as exc:
            raison = exc if isinstance(exc, image.ImageRefusee) else resumer(exc)
            journal.warning("%s : image non téléchargée (%s), nouvel essai plus tard", nom(vehicule, details), raison)

    async def cycle(self, horloge: float) -> bool:
        """Fait ce qui est dû à cette heure. Renvoie False si Renault n'a pas été sollicité."""
        appele = False
        if not self.base.existe(self.connexion):
            return appele  # cette tâche va être arrêtée
        if horloge >= self.prochaine_liste:
            appele = True
            try:
                self.prochaine_liste = horloge + (DELAI_LISTE if await self.lister() else PAUSE_MAXIMALE)
            except Exception as exc:
                self.prochaine_liste = horloge + PAUSE_MAXIMALE if self.vehicules else 0
                if isinstance(exc, POUR_TOUT_LE_COMPTE) or not self.vehicules:
                    raise
                journal.warning("Liste des voitures indisponible (%s), relevés avec la précédente", resumer(exc))
        choisis = {vin for vin, (_, suivi, _) in self.base.vehicules(self.utilisateur).items() if suivi}
        dus = [vin for vin in self.vehicules if vin in choisis and vin not in self.sans_donnees]
        # Plus un compte suit de voitures, plus elles sont relevées lentement
        delai = max(self.intervalle, 3600 * APPELS_PAR_RELEVE * len(dus) / APPELS_PAR_HEURE)
        for vin in dus:
            if horloge < self.prochains.get(vin, 0) or not self.base.a_relever(self.connexion, vin):
                continue
            self.prochains[vin], appele = horloge + delai, True
            try:
                await self.relever(self.vehicules[vin])
            except POUR_TOUT_LE_COMPTE:
                raise
            except Exception as exc:
                journal.warning("Relevé impossible (%s), nouvel essai au prochain cycle", resumer(exc))
        return appele

    async def commander(self, vehicule, numero: int, commande: commandes.Commande) -> None:
        """Envoie une commande une seule fois, sans jamais réessayer : la voiture a pu la recevoir malgré une erreur."""
        try:
            async with asyncio.timeout(commandes.DELAI_RENAULT):
                await (vehicule.start_lights() if commande == "phares" else vehicule.start_horn())
            resultat: commandes.Resultat = "envoyee"
        except Exception as exc:
            resultat = resultat_apres(exc)
            journal.warning("Compte %d : commande non confirmée (%s)", self.utilisateur, resumer(exc))
        commandes.noter(self.base.cnx, numero, resultat)

    async def ecouter(self) -> None:
        """Envoie les commandes demandées sur le site, à côté des relevés, qui peuvent être en pause."""
        signale = False
        while True:
            try:
                for numero, vin, commande in commandes.demandees(self.base.cnx, self.connexion):
                    if vin in self.vehicules and commandes.prendre(self.base.cnx, numero):
                        await self.commander(self.vehicules[vin], numero, commande)
                signale = False
            except Exception as exc:
                if not signale:
                    journal.warning("Compte %d : commandes indisponibles (%s)", self.utilisateur, resumer(exc))
                signale = True
            await asyncio.sleep(DELAI_COMMANDES)

    async def tourner(self) -> None:
        """Relève jusqu'à ce que Renault ferme la session. Aucune panne n'arrête la collecte de ce compte (EF-04)."""
        horloge, echecs, statut, joint, ferme = asyncio.get_running_loop().time, 0, None, False, False
        while True:
            pause = DELAI_BASE
            try:
                if ferme:
                    self.base.noter_connexion(self.connexion, "a_reconnecter", fermee=True)
                    journal.error("Compte %d : Renault a fermé l'accès, reconnectez-vous sur le site.", self.utilisateur)
                    return
                if await self.cycle(horloge()):
                    echecs, joint = 0, True
                if joint and statut != "active":
                    statut = self.signaler("active")
            except Exception as exc:
                code, joint = code_gigya(exc), False
                if ferme := ferme or code in SESSION_FERMEE:
                    pause = 0 if code else DELAI_BASE  # sans code : la base n'a pas pu être modifiée
                else:
                    # Un quota dépassé ne se libère pas en une minute
                    pause = self.intervalle if isinstance(exc, QuotaLimitException) else PREMIERE_PAUSE
                    pause = PAUSE_MAXIMALE if code in A_VALIDER else min(pause * 2**echecs, PAUSE_MAXIMALE)
                    echecs = min(echecs + 1, 10)
                    journal.warning("Compte %d : relevé impossible (%s), nouvel essai dans %d s", self.utilisateur, resumer(exc), pause)
                    if code in A_VALIDER and statut != "a_valider":
                        statut = self.signaler("a_valider")
            await asyncio.sleep(pause)

    def signaler(self, statut: str) -> str | None:
        try:
            self.base.noter_connexion(self.connexion, statut)
            return statut
        except sqlite3.Error as exc:
            journal.warning("Base indisponible (%s)", exc)
            return None


async def suivre(base: Base, utilisateur: int, connexion: int, acces: dict, intervalle: int, decalage: float) -> None:
    await asyncio.sleep(decalage)
    # Une session par compte : aucun cookie de Renault n'est partagé entre deux personnes
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as web:
        client = RenaultClient(websession=web, locale=acces["locale"])
        client.session.set_login_token(acces["login_token"])
        collecteur = Collecteur(client, base, utilisateur, connexion, intervalle)
        ecoute = asyncio.create_task(collecteur.ecouter())
        try:
            await collecteur.tourner()
        finally:
            ecoute.cancel()
            await asyncio.gather(ecoute, return_exceptions=True)


def signaler_un_arret(tache: asyncio.Task[None]) -> None:
    if not tache.cancelled() and (panne := tache.exception()):
        journal.error("La collecte d'un compte s'est arrêtée (%s). Relancez Rétro.", resumer(panne))


class Collecte:
    """Une tâche par accès My Renault, pour qu'un compte en panne ne bloque pas les autres."""

    def __init__(self, base: Base, coffre: Coffre, intervalle: int) -> None:
        self.base, self.coffre, self.intervalle = base, coffre, intervalle
        self.taches: dict[int, asyncio.Task[None]] = {}  # par numéro de connexion
        self.illisibles: dict[int, str] = {}
        self.cle_suspecte = False
        self.fermeture: asyncio.Task[None] | None = None
        self.reports: dict[int, float] = {}  # fermetures à réessayer plus tard

    async def ajuster(self, decalage: float = 0) -> None:
        """Lance la collecte des nouveaux accès, et arrête celle des accès remplacés ou supprimés."""
        connexions = {numero: reste for numero, *reste in self.base.connexions()}
        for numero in self.taches.keys() - connexions.keys():
            self.taches.pop(numero).cancel()
        for numero, (utilisateur, compte, cle, chiffre) in connexions.items():
            if numero in self.taches:
                continue
            try:
                acces = self.coffre.ouvrir(compte, cle, chiffre)
            except (CoffreError, OSError) as exc:
                # Jamais effacé : la clé peut être remise en place, et la collecte reprendra toute seule
                if self.illisibles.get(numero) != str(exc):
                    self.base.noter_connexion(numero, "a_reconnecter")
                    journal.error("%s", exc)
                    self.illisibles[numero], self.cle_suspecte = str(exc), True
                continue
            if not self.base.cle_positions(utilisateur):
                journal.warning("Compte %d : positions non enregistrées, il faut d'abord les protéger dans « Mon compte », sur le site.", utilisateur)
            attente = decalage * len(self.taches)
            self.taches[numero] = tache = asyncio.create_task(
                suivre(self.base, utilisateur, numero, acces, self.intervalle, attente)
            )
            tache.add_done_callback(signaler_un_arret)

    def fermer_les_acces(self) -> None:
        """À part : une réponse lente de Renault ne retarde pas la collecte."""
        if not self.fermeture or self.fermeture.done():
            self.fermeture = asyncio.create_task(self._fermer_les_acces())

    async def _fermer_les_acces(self) -> None:
        """Demande à Renault d'annuler les accès retirés du site, puis les efface."""
        try:
            for numero in self.base.fermetures():
                horloge = asyncio.get_running_loop().time()
                if horloge < self.reports.get(numero, 0):
                    continue
                # Relue juste avant : la clé a pu changer pendant que Renault répondait à la demande précédente
                compte, cle, chiffre, demandee_le = self.base.fermeture(numero)
                if not await self._fermer(compte, cle, chiffre, demandee_le):
                    # Au moins un essai, même si Rétro est resté éteint depuis la demande
                    if time.time() - demandee_le <= DUREE_FERMETURE:
                        self.reports[numero] = horloge + PAUSE_FERMETURE
                        continue
                    journal.warning("Sessions My Renault toujours pas fermées après 24 heures : l'accès est effacé.")
                self.reports.pop(numero, None)
                self.base.oublier_fermeture(numero)
        except sqlite3.Error as exc:
            journal.warning("Base indisponible (%s)", exc)

    async def _fermer(self, compte: str, cle: str, chiffre: bytes, demandee_le: int) -> bool:
        """Faux s'il faut réessayer."""
        try:
            acces = self.coffre.ouvrir(compte, cle, chiffre)
        except (CoffreError, OSError):
            # Sans citer le compte, peut-être supprimé. La clé peut être remise en place.
            journal.warning("Sessions My Renault non fermées : accès illisible, nouvel essai dans %d s", PAUSE_FERMETURE)
            return False
        if self._reconnecte(compte, acces, demandee_le):
            journal.info("Sessions My Renault laissées ouvertes : ce compte s'est reconnecté depuis")
            return True
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30)) as web:
                await fermer_les_sessions(web, acces["locale"], acces["login_token"])
        except Exception as exc:
            if code_gigya(exc) not in SESSION_FERMEE:
                journal.warning("Sessions My Renault non fermées (%s), nouvel essai dans %d s", resumer(exc), PAUSE_FERMETURE)
                return False
            journal.warning("Renault avait déjà fermé l'accès de Rétro : impossible de fermer les autres sessions avec lui")
            return True
        journal.info("Sessions My Renault fermées, à la demande de l'utilisateur")
        return True

    def _reconnecte(self, compte: str, acces: dict, demandee_le: int) -> bool:
        """Vrai si le même compte My Renault a été connecté depuis : la fermeture couperait aussi ce nouvel accès."""
        recentes = self.base.connexions_depuis(demandee_le)
        for numero, _, autre_compte, cle, chiffre in self.base.connexions():
            if numero not in recentes:
                continue
            try:
                autre = self.coffre.ouvrir(autre_compte, cle, chiffre)
            except (CoffreError, OSError):
                autre = {}
            if "personne" in acces and "personne" in autre:
                if acces["personne"] == autre["personne"]:
                    return True
            elif autre_compte == compte:  # accès d'une version précédente
                return True
        return False

    async def arreter(self) -> None:
        taches = [*self.taches.values(), *([self.fermeture] if self.fermeture else [])]
        for tache in taches:
            tache.cancel()
        await asyncio.gather(*taches, return_exceptions=True)


async def patienter(arret: asyncio.Event, delai: float) -> None:
    try:
        await asyncio.wait_for(arret.wait(), timeout=delai)
    except TimeoutError:
        pass


async def tourner(reglages: Reglages, arret: asyncio.Event) -> None:
    base = Base(reglages.base)
    collecte = Collecte(base, reglages.coffre, reglages.intervalle)
    pret, signale = False, None
    prix = asyncio.create_task(suivre_les_prix(base, dossier_des_prix(reglages.base)))
    try:
        while not arret.is_set():
            # Attendre quelle que soit la panne : le site, lancé avec la collecte, s'arrêterait avec elle (ENF-11)
            try:
                collecte.fermer_les_acces()  # en premier : un accès n'est pas gardé plus longtemps si la clé est inutilisable
                if collecte.cle_suspecte:  # sinon, se reconnecter sur le site ne servirait à rien
                    await asyncio.to_thread(reglages.coffre.preparer)
                    collecte.cle_suspecte = False
                if not pret:
                    await asyncio.to_thread(reglages.coffre.preparer)  # peut prendre dix secondes : le site répond pendant ce temps
                    await collecte.ajuster(DECALAGE)
                    pret = True
                    journal.info("Collecteur démarré, un relevé toutes les %d s", reglages.intervalle)
                    if not collecte.taches:
                        journal.info("Aucun compte connecté à My Renault : ouvrez « Connecter ma voiture » sur le site.")
                else:
                    await collecte.ajuster()
                signale = None
            except Exception as exc:
                if str(exc) != signale:
                    signale = str(exc)
                    journal.warning("Clé ou base inutilisable (%s : %s). Nouvel essai toutes les %d s.", type(exc).__name__, exc, DELAI_BASE)
            await patienter(arret, DELAI_BASE)
    finally:
        prix.cancel()
        await asyncio.gather(prix, collecte.arreter(), return_exceptions=True)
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
