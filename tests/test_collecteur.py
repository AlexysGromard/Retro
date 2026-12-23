import asyncio
import sqlite3
from types import SimpleNamespace

import aiohttp
import pytest
from marshmallow import ValidationError
from renault_api.exceptions import NotAuthenticatedException, RenaultException
from renault_api.gigya.exceptions import GigyaResponseException
from renault_api.kamereon.exceptions import (
    FailedForwardException,
    KamereonResponseException,
    QuotaLimitException,
    ResourceNotFoundException,
)

from retro import coffre
from retro import collecteur as module
from retro.base import Base
from retro.collecteur import DELAI_LISTE, AccesExpire, Collecteur, tourner
from retro.reglages import Reglages


class FauxVehicule:
    """Véhicule factice : n'expose que des lectures, comme le collecteur doit s'y limiter."""

    def __init__(self, vin, cockpit=None, position=None):
        self.vin = vin
        self.cockpit, self.position = cockpit, position
        self.details = SimpleNamespace(
            get_model_label=lambda: "Clio", get_model_code=lambda: "CL61VP", get_energy_code=lambda: "GASLN"
        )
        self.appels = 0
        self.panne = None  # erreur levée par toutes les lectures

    async def get_details(self):
        return self.details

    async def get_cockpit(self):
        self.appels += 1
        if self.panne:
            raise self.panne
        if self.cockpit is None:
            raise ResourceNotFoundException("err.func.wired.notFound", "absent")
        return self.cockpit

    async def get_location(self):
        if self.panne:
            raise self.panne
        if self.position is None:
            raise ResourceNotFoundException("err.func.wired.notFound", "absent")
        return self.position

    def __getattr__(self, nom):
        raise AssertionError(f"Le collecteur ne doit pas appeler {nom}")


class FauxCompte:
    def __init__(self, vehicules):
        self.vehicules = vehicules

    async def get_api_vehicles(self):
        return self.vehicules


class FauxClient:
    def __init__(self, vehicules, erreur=None):
        self.vehicules, self.erreur, self.listes = vehicules, erreur, 0

    async def get_api_accounts(self):
        if self.erreur:
            raise self.erreur
        self.listes += 1
        return [FauxCompte(self.vehicules)]


COCKPIT = SimpleNamespace(totalMileage=5689, fuelAutonomy=176, fuelQuantity=9)
POSITION = SimpleNamespace(gpsLatitude=47.2, gpsLongitude=-1.5, lastUpdateTime="2026-12-09T08:00:00Z")


def releves(base):
    return base.cnx.execute("SELECT kilometrage, latitude, autonomie FROM releves").fetchall()


def test_releve_enregistre_puis_deduplique(tmp_path):
    base = Base(tmp_path / "b.sqlite")
    collecteur = Collecteur(FauxClient([FauxVehicule("VF1ATEST000001234", COCKPIT, POSITION)]), base)
    asyncio.run(collecteur.cycle(0))
    asyncio.run(collecteur.cycle(600))
    assert releves(base) == [(5689, 47.2, 176)]


def test_vehicule_sans_donnees_ignore_sans_bloquer_les_autres(tmp_path, caplog):
    base = Base(tmp_path / "b.sqlite")
    twingo = FauxVehicule("VF1BTEST000004321")
    client = FauxClient([twingo, FauxVehicule("VF1ATEST000001234", COCKPIT, POSITION)])
    collecteur = Collecteur(client, base)
    asyncio.run(collecteur.cycle(0))
    asyncio.run(collecteur.cycle(600))
    assert releves(base) == [(5689, 47.2, 176)]
    assert base.cnx.execute("SELECT vin FROM vehicules ORDER BY id").fetchall() == [
        ("VF1BTEST000004321",),  # connu, sans aucun relevé
        ("VF1ATEST000001234",),
    ]
    assert twingo.appels == 1  # pas de nouvel essai avant la prochaine liste
    asyncio.run(collecteur.cycle(DELAI_LISTE))
    assert twingo.appels == 2 and client.listes == 2
    assert "VF1BTEST000004321" not in caplog.text and "…4321" in caplog.text  # VIN complet jamais journalisé


def test_donnees_partielles_enregistrees(tmp_path):
    base = Base(tmp_path / "b.sqlite")
    asyncio.run(Collecteur(FauxClient([FauxVehicule("VF1ATEST000001234", COCKPIT, None)]), base).cycle(0))
    assert releves(base) == [(5689, None, 176)]


def test_acces_refuse_signale(tmp_path):
    client = FauxClient([], erreur=GigyaResponseException(403005, "Unauthorized user"))
    with pytest.raises(AccesExpire):
        asyncio.run(Collecteur(client, Base(tmp_path / "b.sqlite")).cycle(0))


def test_autre_erreur_renault_remontee(tmp_path):
    client = FauxClient([], erreur=RenaultException("panne"))
    with pytest.raises(RenaultException):
        asyncio.run(Collecteur(client, Base(tmp_path / "b.sqlite")).cycle(0))


@pytest.mark.parametrize(
    "panne",
    [
        FailedForwardException("err.tech.wired.kamereon-proxy", "panne"),
        QuotaLimitException("err.func.wired.overloaded", "quota"),
        KamereonResponseException("502000", "code inconnu"),
        aiohttp.ClientError(),
        TimeoutError(),
        # Réponses tronquées ou incomplètes, que renault-api ne transforme pas en RenaultException
        ValueError("response.accounts is None"),
        ValidationError("Not a valid number."),
    ],
    ids=lambda exc: type(exc).__name__,
)
def test_panne_passagere_reprise_au_cycle_suivant_sans_bloquer_les_autres(tmp_path, panne):
    base = Base(tmp_path / "b.sqlite")
    clio = FauxVehicule("VF1ATEST000001234", COCKPIT, POSITION)
    autre = FauxVehicule("VF1CTEST000005678", COCKPIT, POSITION)
    collecteur = Collecteur(FauxClient([clio, autre]), base)
    clio.panne = panne
    asyncio.run(collecteur.cycle(0))
    assert len(releves(base)) == 1  # l'autre véhicule est relevé
    clio.panne = None
    asyncio.run(collecteur.cycle(600))
    assert len(releves(base)) == 2


def test_vehicule_sans_services_connectes_ignore(tmp_path):
    twingo = FauxVehicule("VF1BTEST000004321")
    twingo.panne = KamereonResponseException("err.func.lkcd-authorization.failure", "refusé")
    collecteur = Collecteur(FauxClient([twingo]), Base(tmp_path / "b.sqlite"))
    asyncio.run(collecteur.cycle(0))
    asyncio.run(collecteur.cycle(600))
    assert twingo.appels == 1


def test_acces_expire_pendant_un_releve_signale(tmp_path):
    clio = FauxVehicule("VF1ATEST000001234", COCKPIT, POSITION)
    collecteur = Collecteur(FauxClient([clio]), Base(tmp_path / "b.sqlite"))
    asyncio.run(collecteur.cycle(0))
    clio.panne = NotAuthenticatedException("Authentication expired.")
    with pytest.raises(AccesExpire):
        asyncio.run(collecteur.cycle(600))
    clio.panne = None
    asyncio.run(collecteur.cycle(4200))
    assert clio.appels == 3


def test_nouvelle_connexion_prise_en_compte_sans_redemarrage(tmp_path, monkeypatch):
    chemin = tmp_path / "secrets" / "renault.json"
    coffre.ecrire(chemin, {"locale": "fr_FR", "login_token": "ancien"})
    monkeypatch.setattr(module, "DELAI_ACCES_REFUSE", 0)
    jetons = []

    async def scenario():
        arret = asyncio.Event()

        async def cycle(self, horloge):
            jetons.append(self.client.session.login_token)
            if len(jetons) == 1:
                coffre.ecrire(chemin, {"locale": "fr_FR", "login_token": "nouveau"})
                raise AccesExpire
            arret.set()

        monkeypatch.setattr(Collecteur, "cycle", cycle)
        reglages = Reglages(base=tmp_path / "b.sqlite", coffre=chemin, intervalle=600)
        await asyncio.wait_for(tourner(reglages, arret), timeout=5)

    asyncio.run(scenario())
    assert jetons == ["ancien", "nouveau"]


def test_reconnexion_avec_un_autre_compte_relit_la_liste(tmp_path, monkeypatch):
    chemin = tmp_path / "secrets" / "renault.json"
    coffre.ecrire(chemin, {"locale": "fr_FR", "login_token": "ancien"})
    monkeypatch.setattr(module, "DELAI_ACCES_REFUSE", 0)
    listes = []

    async def scenario():
        arret = asyncio.Event()

        async def cycle(self, horloge):
            listes.append(list(self.vehicules))
            if len(listes) == 1:
                self.vehicules = ["véhicule de l'ancien compte"]
                raise AccesExpire
            arret.set()

        monkeypatch.setattr(Collecteur, "cycle", cycle)
        reglages = Reglages(base=tmp_path / "b.sqlite", coffre=chemin, intervalle=600)
        await asyncio.wait_for(tourner(reglages, arret), timeout=5)

    asyncio.run(scenario())
    assert listes == [[], []]


def test_connexion_attendue_puis_collecte_sans_redemarrage(tmp_path, monkeypatch, caplog):
    chemin = tmp_path / "secrets" / "renault.json"
    monkeypatch.setattr(module, "DELAI_CONNEXION", 0.01)
    jetons = []

    async def scenario():
        arret = asyncio.Event()

        async def cycle(self, horloge):
            jetons.append(self.client.session.login_token)
            arret.set()

        monkeypatch.setattr(Collecteur, "cycle", cycle)
        reglages = Reglages(base=tmp_path / "b.sqlite", coffre=chemin, intervalle=600)
        collecte = asyncio.create_task(tourner(reglages, arret))
        await asyncio.sleep(0.2)
        # La base n'existe pas encore : l'API en déduit que la connexion manque
        assert not collecte.done() and not reglages.base.exists()
        coffre.ecrire(chemin, {"locale": "fr_FR", "login_token": "jeton"})
        await asyncio.wait_for(collecte, timeout=5)

    asyncio.run(scenario())
    assert jetons == ["jeton"]
    assert caplog.text.count("retro.connexion") == 1  # signalé une fois, pas à chaque essai


def test_acces_supprime_pendant_la_collecte_attend_une_nouvelle_connexion(tmp_path, monkeypatch):
    chemin = tmp_path / "secrets" / "renault.json"
    coffre.ecrire(chemin, {"locale": "fr_FR", "login_token": "ancien"})
    monkeypatch.setattr(module, "DELAI_ACCES_REFUSE", 0)
    monkeypatch.setattr(module, "DELAI_CONNEXION", 0.01)

    async def scenario():
        arret = asyncio.Event()

        async def cycle(self, horloge):
            chemin.unlink()
            raise AccesExpire

        monkeypatch.setattr(Collecteur, "cycle", cycle)
        reglages = Reglages(base=tmp_path / "b.sqlite", coffre=chemin, intervalle=600)
        collecte = asyncio.create_task(tourner(reglages, arret))
        await asyncio.sleep(0.2)
        assert not collecte.done()
        arret.set()
        await asyncio.wait_for(collecte, timeout=5)

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "panne", [ValueError("réponse incomplète"), sqlite3.OperationalError("disque plein")], ids=lambda exc: type(exc).__name__
)
def test_erreur_imprevue_sans_arreter_la_collecte(tmp_path, monkeypatch, caplog, panne):
    # Le site s'arrête avec la collecte : une panne de Renault ne doit pas fermer l'historique (ENF-11)
    chemin = tmp_path / "secrets" / "renault.json"
    coffre.ecrire(chemin, {"locale": "fr_FR", "login_token": "jeton"})
    cycles = []

    async def scenario():
        arret = asyncio.Event()

        async def cycle(self, horloge):
            cycles.append(horloge)
            if len(cycles) == 1:
                raise panne
            arret.set()

        monkeypatch.setattr(Collecteur, "cycle", cycle)
        reglages = Reglages(base=tmp_path / "b.sqlite", coffre=chemin, intervalle=0)
        await asyncio.wait_for(tourner(reglages, arret), timeout=5)

    asyncio.run(scenario())
    assert len(cycles) == 2 and type(panne).__name__ in caplog.text


def test_acces_expire_pendant_la_liste_signale(tmp_path):
    class CompteExpire:
        async def get_api_vehicles(self):
            raise NotAuthenticatedException("Authentication expired.")

    class ClientExpire:
        async def get_api_accounts(self):
            return [CompteExpire()]

    with pytest.raises(AccesExpire):
        asyncio.run(Collecteur(ClientExpire(), Base(tmp_path / "b.sqlite")).cycle(0))
