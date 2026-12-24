import time

import pytest
from appareil import Appareil
from fastapi.testclient import TestClient

from retro import coffre
from retro.api import creer_api


class Navigateur(TestClient):
    """Client qui se présente comme le site ouvert dans un navigateur, avec ses cookies."""

    def __init__(self, *args, origine="http://localhost:8000", **options):
        api = creer_api(*args, origine=origine, **options)
        super().__init__(api, base_url=origine, headers={"Origin": origine}, follow_redirects=False)
        self.origine = origine

    def inscrire(self, appareil=None):
        appareil = appareil or Appareil(self.origine)
        options = self.post("/api/inscription/options").json()
        assert self.post("/api/inscription", json=appareil.creer(options)).status_code == 204
        return appareil


@pytest.fixture(autouse=True)
def loin_des_vrais_fichiers(tmp_path, monkeypatch):
    """Un test qui oublierait un réglage ne touche ni la vraie base, ni le vrai accès, ni ses clés."""
    monkeypatch.setenv("HOME", str(tmp_path / "maison"))
    for nom in ("BASE", "COFFRE", "CLES"):
        monkeypatch.setenv(f"RETRO_{nom}", str(tmp_path / "oublie" / nom))
    monkeypatch.setattr(coffre, "exclure_des_sauvegardes", lambda dossier: None)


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
    """Navigateur déjà connecté à un compte neuf."""

    def connecte(*args, **options):
        navigateur = Navigateur(*args, **options)
        navigateur.inscrire()
        return navigateur

    return connecte
