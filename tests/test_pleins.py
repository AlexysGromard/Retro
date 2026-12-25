"""Niveaux de carburant, et corrections que le serveur garde sans pouvoir les lire."""

import os
import sqlite3
from contextlib import closing

import pytest
from appareil import b64

from retro.base import Base, Etat
from retro.comptes import Comptes
from retro.positions import TAILLE_CORRECTION

QUAND = "2026-12-01T09:00:00+00:00"


@pytest.fixture
def base(tmp_path):
    base = Base(tmp_path / "b.sqlite")
    yield base
    base.fermer()


@pytest.fixture
def api(tmp_path, connecte):
    return connecte(tmp_path / "b.sqlite")


@pytest.fixture
def clio(base, api):
    clio = base.vehicule(1, "VF1ATEST000001234", "Clio", None, None, QUAND)
    for heure, etat in (
        ("08:00", Etat(100, 47.2, -1.5, "2026-12-01T07:55:00Z", 176, 9)),
        ("08:30", Etat(100, 47.3, -1.5, "2026-12-01T08:25:00Z", 176, 9)),  # seule la position change
        ("08:40", Etat(110)),
        ("08:50", Etat(110, autonomie=0, carburant=0)),  # zéro : valeur manquante
        ("09:00", Etat(110, autonomie=700, carburant=38)),
    ):
        base.enregistrer(clio, etat, f"2026-12-01T{heure}:00+00:00")
    return clio


def corriger(api, voiture, correction=None, vu_le=QUAND):
    chiffree = correction and b64(correction)
    return api.put(f"/api/vehicules/{voiture}/pleins", json={"vuLe": vu_le, "chiffree": chiffree}).status_code


def test_niveaux_regroupes(api, clio):
    niveau = {"kilometrage": 100, "litres": 9, "autonomieKm": 176, "depuis": "2026-12-01T08:00:00Z", "jusqua": "2026-12-01T08:30:00Z"}
    plein = {"kilometrage": 110, "litres": 38, "autonomieKm": 700, "depuis": "2026-12-01T09:00:00Z", "jusqua": "2026-12-01T09:00:00Z"}
    assert api.get(f"/api/vehicules/{clio}/reservoir").json() == {"carburant": None, "niveaux": [niveau, plein], "corrections": []}


def test_retour_a_un_niveau_deja_vu(base, api, clio):
    """Deux moments séparés ne se regroupent pas : la hausse entre les deux disparaîtrait."""
    base.enregistrer(clio, Etat(110, autonomie=176, carburant=9), "2026-12-01T09:05:00+00:00")
    base.enregistrer(clio, Etat(110, autonomie=700, carburant=38), "2026-12-01T09:10:00+00:00")
    assert [n["litres"] for n in api.get(f"/api/vehicules/{clio}/reservoir").json()["niveaux"]] == [9, 38, 9, 38]


def test_carburant_choisi(api, clio):
    adresse = f"/api/vehicules/{clio}/carburant"
    assert [api.put(adresse, json={"carburant": c}).status_code for c in ("E10", "SP98", "Eau")] == [204, 204, 422]
    assert api.get(f"/api/vehicules/{clio}/reservoir").json()["carburant"] == "SP98"


def test_correction_remplacee_puis_retiree(api, clio):
    lire = lambda: api.get(f"/api/vehicules/{clio}/reservoir").json()["corrections"]  # noqa: E731
    une, autre = os.urandom(TAILLE_CORRECTION), os.urandom(TAILLE_CORRECTION)
    assert corriger(api, clio, une) == corriger(api, clio, autre, vu_le="2026-12-01T10:00:00+01:00") == 204
    assert lire() == [{"vuLe": "2026-12-01T09:00:00Z", "chiffree": b64(autre)}]
    assert corriger(api, clio) == 204 and lire() == []


def test_correction_sans_plein_refusee(api, clio):
    """Sinon, rien ne limiterait ce qu'un compte peut écrire dans la base."""
    contenu = os.urandom(TAILLE_CORRECTION)
    assert corriger(api, clio, contenu, vu_le="2026-12-01T09:01:00Z") == 404
    assert corriger(api, clio, contenu, vu_le="2026-12-01T08:40:00Z") == 404  # relevé sans carburant
    assert corriger(api, clio, contenu + b"x") == corriger(api, clio, b"en clair") == 422


def test_correction_effacee_avec_ses_releves(tmp_path, base, api, clio):
    recent = "2026-12-20T09:00:00+00:00"
    base.enregistrer(clio, Etat(500, autonomie=700, carburant=40), recent)
    vieille, neuve = os.urandom(TAILLE_CORRECTION), os.urandom(TAILLE_CORRECTION)
    assert corriger(api, clio, vieille) == corriger(api, clio, neuve, vu_le=recent) == 204
    with base.cnx:
        base.cnx.execute("UPDATE releves SET horodatage = replace(horodatage, '2026', '2020'), verifie_le = replace(verifie_le, '2026', '2020') "
                         "WHERE horodatage < '2026-12-02'")
        base.cnx.execute("UPDATE pleins SET vu_le = replace(vu_le, '2026', '2020') WHERE vu_le < '2026-12-02'")
        # Un relevé ancien est ramené à midi : celui-ci y était déjà
        base.cnx.execute("UPDATE releves SET horodatage = '2020-12-01T12:00:00+00:00' WHERE carburant = 38")
        base.cnx.execute("UPDATE pleins SET vu_le = '2020-12-01T12:00:00+00:00' WHERE vu_le < '2021'")
    Comptes(tmp_path / "b.sqlite", "http://localhost:8000").effacer_perime()
    assert base.cnx.execute("SELECT vu_le, correction FROM pleins").fetchall() == [(recent, neuve)]
    assert vieille not in b"".join(f.read_bytes() for f in tmp_path.glob("b.sqlite*"))


def test_correction_supprimee_avec_le_compte(base, api, clio):
    assert corriger(api, clio, os.urandom(TAILLE_CORRECTION)) == 204
    depart = {"compte": api.get("/api/compte").json()["identifiant"], "fermerSessions": False}
    assert api.post("/api/compte/suppression", json=depart).status_code == 204
    assert base.cnx.execute("SELECT COUNT(*) FROM pleins").fetchone() == (0,)


def test_base_d_une_version_precedente(tmp_path):
    base = Base(tmp_path / "vieille.sqlite")
    voiture = base.vehicule(None, "VF1ATEST000001234", "Clio", None, None, QUAND)
    base.fermer()
    with closing(sqlite3.connect(tmp_path / "vieille.sqlite")) as cnx, cnx:
        cnx.execute("DROP TABLE pleins")
        cnx.execute("ALTER TABLE vehicules DROP COLUMN carburant")
    base = Base(tmp_path / "vieille.sqlite")
    assert base.cnx.execute("SELECT id, carburant FROM vehicules").fetchall() == [(voiture, None)]
    assert base.cnx.execute("SELECT COUNT(*) FROM pleins").fetchone() == (0,)
    base.fermer()
