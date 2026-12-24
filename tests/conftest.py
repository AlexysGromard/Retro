import time

import aiohttp
import pytest
from appareil import Appareil
from fastapi.testclient import TestClient
from faux_renault import FauxRenault
from proprietaire import Proprietaire
from renault_api import const

from retro import coffre
from retro.api import creer_api


class Navigateur(TestClient):
    """Client qui se présente comme le site ouvert dans un navigateur, avec ses cookies."""

    def __init__(self, *args, origine="http://localhost:8000", **options):
        api = creer_api(*args, origine=origine, **options)
        super().__init__(api, base_url=origine, headers={"Origin": origine}, follow_redirects=False)
        self.origine = origine

    def inscrire(self, appareil=None, proprietaire=None):
        """Crée un compte, avec la clé de ses positions si un propriétaire est indiqué."""
        appareil = appareil or Appareil(self.origine)
        options = self.post("/api/inscription/options").json()
        cle = {"cle": proprietaire.protection()} if proprietaire else {}
        assert self.post("/api/inscription", json=appareil.creer(options) | cle).status_code == 204
        self.proprietaire, self.appareil = proprietaire, appareil
        return appareil

    def en_clair(self, vehicule, position):
        """Position comme le site l'affiche, déchiffrée avec la clé de l'utilisateur."""
        latitude, longitude = self.proprietaire.ouvrir(vehicule, position["chiffree"])
        return {"latitude": latitude, "longitude": longitude, "transmiseLe": position["transmiseLe"]}


@pytest.fixture(autouse=True)
def loin_des_vrais_fichiers(tmp_path, monkeypatch):
    """Un test qui oublierait un réglage ne touche ni la vraie base, ni le vrai accès, ni ses clés."""
    monkeypatch.setenv("HOME", str(tmp_path / "maison"))
    for nom in ("BASE", "CLES"):
        monkeypatch.setenv(f"RETRO_{nom}", str(tmp_path / "oublie" / nom))
    monkeypatch.setattr(coffre, "exclure_des_sauvegardes", lambda dossier: None)


@pytest.fixture(autouse=True)
def jamais_renault(monkeypatch):
    """Aucun test ne sort de l'ordinateur, même s'il oublie de remplacer Renault."""
    vraie = aiohttp.ClientSession._request

    async def garder(self, methode, adresse, **options):
        assert str(adresse).startswith("http://127.0.0.1:"), f"Adresse interdite : {adresse}"
        return await vraie(self, methode, adresse, **options)

    monkeypatch.setattr(aiohttp.ClientSession, "_request", garder)


@pytest.fixture
def renault(monkeypatch):
    faux = FauxRenault()
    for nom in (const.CONF_GIGYA_URL, const.CONF_KAMEREON_URL):
        monkeypatch.setitem(const.AVAILABLE_LOCALES["fr_FR"], nom, faux.adresse)
    yield faux
    faux.arreter()


@pytest.fixture
def avancer(monkeypatch):
    """Avance l'horloge de quelques secondes."""
    vrai, decalage = time.time, [0]
    monkeypatch.setattr(time, "time", lambda: vrai() + decalage[0])

    def avancer(secondes):
        decalage[0] += secondes

    return avancer


@pytest.fixture
def connecte():
    """Navigateur déjà connecté à un compte neuf, dont les positions sont chiffrées."""

    def connecte(*args, appareil=None, proprietaire=True, **options):
        navigateur = Navigateur(*args, **options)
        navigateur.inscrire(appareil, Proprietaire() if proprietaire is True else proprietaire)
        return navigateur

    return connecte
