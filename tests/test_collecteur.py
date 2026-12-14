import asyncio
from types import SimpleNamespace

import pytest
from renault_api.exceptions import RenaultException
from renault_api.gigya.exceptions import GigyaResponseException
from renault_api.kamereon.exceptions import KamereonResponseException

from retro.base import Base
from retro.collecteur import DELAI_LISTE, AccesExpire, Collecteur


class FauxVehicule:
    """Véhicule factice : n'expose que des lectures, comme le collecteur doit s'y limiter."""

    def __init__(self, vin, cockpit=None, position=None):
        self.vin = vin
        self.cockpit, self.position = cockpit, position
        self.details = SimpleNamespace(
            get_model_label=lambda: "Clio", get_model_code=lambda: "CL61VP", get_energy_code=lambda: "GASLN"
        )
        self.appels = 0

    async def get_details(self):
        return self.details

    async def get_cockpit(self):
        self.appels += 1
        if self.cockpit is None:
            raise KamereonResponseException("err.func.wired.notFound", "absent")
        return self.cockpit

    async def get_location(self):
        if self.position is None:
            raise KamereonResponseException("err.func.wired.notFound", "absent")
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
