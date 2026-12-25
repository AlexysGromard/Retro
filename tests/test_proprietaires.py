"""Chaque compte ne voit que ses voitures (US-6, ENF-01)."""

import sqlite3
from contextlib import closing

import pytest

from retro.base import Base, Etat

VIN = "VF1ATEST000001234"
DEBUT = "2026-12-01T08:00:00+00:00"


@pytest.fixture
def base(tmp_path):
    base = Base(tmp_path / "b.sqlite")
    yield base
    base.fermer()


@pytest.fixture
def alice(tmp_path, connecte):
    return connecte(tmp_path / "b.sqlite")


@pytest.fixture
def bob(alice, tmp_path, connecte):
    return connecte(tmp_path / "b.sqlite")


def suivre(base, navigateur, kilometrage, vin=VIN):
    """Voiture suivie par ce compte, avec un relevé."""
    compte = base.utilisateurs()[navigateur.get("/api/compte").json()["identifiant"]]
    voiture = base.vehicule(compte, vin, "Clio", None, None, DEBUT)
    base.enregistrer(voiture, Etat(kilometrage, 47.2, -1.5, carburant=30), DEBUT)
    base.enregistrer_image(voiture, "adresse", b"image")
    return voiture


def adresses_par_voiture(navigateur):
    """Toutes les adresses de l'API qui désignent une voiture, y compris celles qui seront ajoutées plus tard."""
    routes = [(r.path, m) for r in navigateur.app.routes if "{vehicule_id}" in getattr(r, "path", "") for m in r.methods]
    assert len(routes) >= 3
    return routes


def test_voiture_d_un_autre_comme_si_elle_n_existait_pas(base, alice, bob):
    voiture = suivre(base, alice, 100)
    suivre(base, bob, 900, "VF1BTEST000004321")
    for chemin, methode in adresses_par_voiture(alice):
        suite = "?depuis=2026-01-01T00:00:00Z"
        corps = {"carburant": "E10", "vuLe": DEBUT, "chiffree": None, "commande": "phares"} if methode != "GET" else None
        a_elle, a_un_autre, inexistante = (
            navigateur.request(methode, chemin.replace("{vehicule_id}", str(numero)) + suite, json=corps)
            for navigateur, numero in ((alice, voiture), (bob, voiture), (bob, 99))
        )
        # Alice n'est pas connectée à My Renault : sa commande est refusée, mais sa voiture est reconnue
        assert a_elle.status_code in (200, 204) if methode != "POST" else a_elle.status_code == 409, chemin
        assert a_un_autre.status_code == 404, chemin
        assert (a_un_autre.content, dict(a_un_autre.headers)) == (inexistante.content, dict(inexistante.headers)), chemin


def test_chacun_sa_liste(base, alice, bob):
    voiture = suivre(base, alice, 100)
    assert [v["id"] for v in alice.get("/api/vehicules").json()] == [voiture]
    assert bob.get("/api/vehicules").json() == []


def test_acheteur_sans_les_trajets_du_vendeur(base, alice, bob):
    vendue = suivre(base, alice, 100)
    achetee = suivre(base, bob, 250)
    assert vendue != achetee
    lire = "/api/vehicules/{}/kilometrage"
    assert [p["kilometrage"] for p in alice.get(lire.format(vendue)).json()] == [100]  # le vendeur garde les siens
    assert [p["kilometrage"] for p in bob.get(lire.format(achetee)).json()] == [250]


def test_releves_d_avant_les_comptes_donnes_au_premier_seulement(base, tmp_path, connecte):
    voiture = base.vehicule(None, VIN, "Clio", None, None, DEBUT)
    premier, second = connecte(tmp_path / "b.sqlite"), connecte(tmp_path / "b.sqlite")
    assert [v["id"] for v in premier.get("/api/vehicules").json()] == [voiture]
    base.vehicule(None, "VF1BTEST000004321", "Zoé", None, None, DEBUT)
    assert second.get("/api/vehicules").json() == []
    troisieme = connecte(tmp_path / "b.sqlite")
    assert troisieme.get("/api/vehicules").json() == []


ANCIENNES_VOITURES = """
CREATE TABLE vehicules (id INTEGER PRIMARY KEY, vin TEXT NOT NULL UNIQUE, modele TEXT, code_modele TEXT, energie TEXT,
    ajoute_le TEXT NOT NULL);
CREATE TABLE releves (id INTEGER PRIMARY KEY, vehicule_id INTEGER NOT NULL REFERENCES vehicules (id), horodatage TEXT NOT NULL,
    verifie_le TEXT NOT NULL, kilometrage REAL, latitude REAL, longitude REAL, position_le TEXT, autonomie REAL, carburant REAL);
INSERT INTO vehicules VALUES (3, 'VF1ATEST000001234', 'Clio', 'CL61VP', 'GASLN', '2026-12-01');
INSERT INTO vehicules VALUES (5, 'VF1BTEST000004321', 'Twingo', NULL, NULL, '2026-12-01');
INSERT INTO releves VALUES (7, 3, '2026-12-01', '2026-12-02', 100, 47.2, -1.5, NULL, 400, 30);
"""
ANCIENS_COMPTES = """
CREATE TABLE utilisateurs (id INTEGER PRIMARY KEY AUTOINCREMENT, identifiant TEXT NOT NULL UNIQUE,
    identifiant_passkey BLOB NOT NULL UNIQUE, cree_le TEXT NOT NULL, codes_gardes INTEGER NOT NULL DEFAULT 0);
INSERT INTO utilisateurs VALUES (4, 'retro-abc234', x'01', '2026-12-23', 0);
"""


@pytest.mark.parametrize(("comptes", "proprietaire"), [("", None), (ANCIENS_COMPTES, 4)], ids=["sans compte", "avec un compte"])
def test_releves_deja_collectes_repris(tmp_path, comptes, proprietaire):
    chemin = tmp_path / "b.sqlite"
    with closing(sqlite3.connect(chemin)) as cnx:
        cnx.executescript(ANCIENNES_VOITURES + comptes)
    for _ in range(2):  # premier lancement après la mise à jour, puis les suivants
        Base(chemin).fermer()
    base = Base(chemin)
    assert base.cnx.execute("SELECT * FROM vehicules ORDER BY id").fetchall() == [
        (3, proprietaire, VIN, "Clio", "CL61VP", "GASLN", "2026-12-01", 1, 1, 1, None),
        (5, proprietaire, "VF1BTEST000004321", "Twingo", None, None, "2026-12-01", 1, 0, 1, None),  # sans relevé
    ]
    assert base.cnx.execute("SELECT id, vehicule_id, kilometrage FROM releves").fetchall() == [(7, 3, 100)]
    assert base.cnx.execute("PRAGMA foreign_key_check").fetchall() == []
    with pytest.raises(sqlite3.IntegrityError):  # les relevés restent bien liés aux voitures
        base.enregistrer(99, Etat(1), DEBUT)
    # Une même voiture peut maintenant être suivie par deux comptes
    with base.cnx:
        base.cnx.execute("INSERT INTO utilisateurs (id, identifiant, identifiant_passkey, cree_le) VALUES (9, 'retro-autre', x'09', '2026-12-24')")
    assert base.vehicule(9, VIN, "Clio", None, None, DEBUT) not in (3, 5)
    base.fermer()
