"""Au-delà de la durée choisie, il ne reste qu'un kilométrage par jour (ENF-34)."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from retro import api, comptes
from retro.base import Base, Etat
from retro.comptes import DUREE_CONFIRMATION, Comptes
from retro.reglages import Mentions

MAINTENANT = datetime(2026, 12, 24, 12, tzinfo=UTC).timestamp()


@pytest.fixture(autouse=True)
def horloge(monkeypatch):
    """Toujours la même date, que `avancer` peut décaler."""
    instant = [MAINTENANT]
    monkeypatch.setattr("time.time", lambda: instant[0])
    return lambda secondes: instant.__setitem__(0, instant[0] + secondes)


@pytest.fixture
def base(tmp_path):
    base = Base(tmp_path / "b.sqlite")
    yield base
    base.fermer()


@pytest.fixture
def alice(tmp_path, connecte):
    return connecte(tmp_path / "b.sqlite")


def compte(navigateur):
    return navigateur.get("/api/compte").json()


def suivre(base, navigateur, *releves, vin="VF1ATEST000001234"):
    """Voiture de ce compte, avec un relevé complet pour chaque date et kilométrage."""
    voiture = base.vehicule(base.utilisateurs()[compte(navigateur)["identifiant"]], vin, "Clio", None, None, releves[0][0])
    for quand, km in releves:
        base.enregistrer(voiture, Etat(km, 47.2, -1.5, quand, 400, 30), quand + "+00:00")
    return voiture


def restants(base, voiture):
    """Date, kilométrage, et vrai si le reste du relevé est encore là."""
    lignes = base.cnx.execute(
        "SELECT horodatage, kilometrage, position, position_le, autonomie, carburant FROM releves WHERE vehicule_id = ? ORDER BY id",
        (voiture,),
    )
    trouves = []
    for quand, km, *reste in lignes:
        assert len({valeur is None for valeur in reste}) == 1, "relevé effacé à moitié"
        trouves.append((quand[:16], km, reste[0] is not None))
    return trouves


def effacer(tmp_path):
    Comptes(tmp_path / "b.sqlite", "http://localhost:8000").effacer_anciens_trajets()


def choisir(navigateur, mois, identifiant=None):
    return navigateur.put("/api/compte/conservation", json={"compte": identifiant or compte(navigateur)["identifiant"], "mois": mois})


def test_un_kilometrage_par_jour_apres_douze_mois(tmp_path, base, alice):
    voiture = suivre(
        base, alice,
        ("2025-12-22T08:00:00", 100), ("2025-12-22T18:00:00", 120), ("2025-12-23T09:00:00", 130),
        ("2025-12-24T08:00:00", 140), ("2025-12-24T11:59:59", 150), ("2025-12-24T12:00:00", 160), ("2026-12-24T08:00:00", 9000),
    )
    effacer(tmp_path)
    assert restants(base, voiture) == [
        ("2025-12-22T18:00", 120, False), ("2025-12-23T09:00", 130, False),
        ("2025-12-24T12:00", 160, True), ("2026-12-24T08:00", 9000, True),
    ]
    # Le graphique garde ses jours
    paliers = alice.get(f"/api/vehicules/{voiture}/kilometrage").json()
    assert [p["kilometrage"] for p in paliers] == [120, 130, 160, 9000]


def test_voiture_garee_depuis_longtemps_encore_visible(tmp_path, base, alice):
    voiture = suivre(base, alice, ("2025-06-01T08:00:00", 100))
    garee = Etat(100, 47.2, -1.5, "2025-06-01T08:00:00", 400, 30)
    base.enregistrer(voiture, garee, "2026-12-24T11:00:00+00:00")  # même état, relu à l'instant
    effacer(tmp_path)
    assert restants(base, voiture) == [("2025-06-01T08:00", 100, True)]


def test_releve_sans_kilometrage_efface_en_entier(tmp_path, base, alice):
    voiture = suivre(base, alice, ("2025-06-01T08:00:00", 100))
    base.enregistrer(voiture, Etat(latitude=48.0, longitude=-1.6), "2025-06-01T09:00:00+00:00")
    effacer(tmp_path)
    assert restants(base, voiture) == [("2025-06-01T08:00", 100, False)]


def test_position_en_clair_d_une_version_precedente_effacee(tmp_path, base, connecte):
    alice = connecte(tmp_path / "b.sqlite", proprietaire=False)
    voiture = suivre(base, alice, ("2025-06-01T08:00:00", 100), ("2026-12-01T08:00:00", 200))
    with base.cnx:
        base.cnx.execute("INSERT INTO positions_en_clair SELECT id, 47.2, -1.5 FROM releves WHERE vehicule_id = ?", (voiture,))
    effacer(tmp_path)
    assert base.cnx.execute("SELECT kilometrage FROM positions_en_clair JOIN releves ON id = releve_id").fetchall() == [(200,)]


def test_chacun_sa_duree(tmp_path, base, alice, connecte):
    bob = connecte(tmp_path / "b.sqlite")
    dates = ("2026-06-01T08:00:00", 100), ("2026-12-01T08:00:00", 200)
    a_alice, a_bob = suivre(base, alice, *dates), suivre(base, bob, *dates)
    assert compte(alice)["moisPositions"] == 12
    assert choisir(alice, 3).status_code == 204  # effacé tout de suite
    assert (compte(alice)["moisPositions"], compte(bob)["moisPositions"]) == (3, 12)
    assert [garde for *_, garde in restants(base, a_alice)] == [False, True]
    assert [garde for *_, garde in restants(base, a_bob)] == [True, True]


def test_plus_de_trace_dans_les_fichiers(tmp_path, base, alice):
    suivre(base, alice, ("2026-06-01T08:00:00", 100), ("2026-12-01T08:00:00", 200))
    contenu = lambda: b"".join(f.read_bytes() for f in tmp_path.glob("b.sqlite*"))  # noqa: E731
    (position,) = base.cnx.execute("SELECT position FROM releves ORDER BY id").fetchone()
    assert position in contenu()
    choisir(alice, 3)
    assert position not in contenu()


@pytest.mark.parametrize("mois", [0, -1, 2, 120, "12 months', '+99 years", None])
def test_duree_inconnue_refusee(base, alice, mois):
    assert choisir(alice, mois).status_code == 422
    assert compte(alice)["moisPositions"] == 12


def test_changer_la_duree_demande_la_passkey_du_bon_compte(tmp_path, base, alice, horloge):
    voiture = suivre(base, alice, ("2026-06-01T08:00:00", 100))
    assert choisir(alice, 1, "retro-autre2").status_code == 409
    identifiant = compte(alice)["identifiant"]
    horloge(DUREE_CONFIRMATION + 1)
    assert choisir(alice, 1).status_code == 403
    alice.cookies.clear()
    assert choisir(alice, 1, identifiant).status_code == 401
    assert restants(base, voiture) == [("2026-06-01T08:00", 100, True)]


def test_effacement_au_lancement_puis_pendant_que_le_site_tourne(tmp_path, base, alice, monkeypatch):
    voiture = suivre(base, alice, ("2025-06-01T08:00:00", 100))
    effaces = []
    monkeypatch.setattr(api, "DELAI_EFFACEMENT", 0.02)
    vrai = Comptes.effacer_anciens_trajets
    monkeypatch.setattr(Comptes, "effacer_anciens_trajets", lambda self: (vrai(self), effaces.append(1)))
    with TestClient(api.creer_api(tmp_path / "b.sqlite"), base_url="http://localhost:8000") as site:
        assert effaces and restants(base, voiture) == [("2025-06-01T08:00", 100, False)]
        base.enregistrer(voiture, Etat(110, 47.2, -1.5, "x", 400, 30), "2025-06-02T08:00:00+00:00")
        fin = datetime.now().timestamp() + 5
        while restants(base, voiture)[-1][2]:
            assert datetime.now().timestamp() < fin
            site.get("/api/session")


def test_base_occupee_reessayee_plus_tard(tmp_path, base, alice, monkeypatch, caplog):
    suivre(base, alice, ("2025-06-01T08:00:00", 100))
    monkeypatch.setattr(comptes.Comptes, "modifier", lambda self: (_ for _ in ()).throw(sqlite3.OperationalError("database is locked")))
    effacer(tmp_path)
    assert "plus tard" in caplog.text


def test_compte_d_une_version_precedente_garde_douze_mois(tmp_path, base, alice):
    base.fermer()
    with closing(sqlite3.connect(tmp_path / "b.sqlite")) as cnx, cnx:
        cnx.execute("ALTER TABLE utilisateurs DROP COLUMN mois_positions")
    Base(tmp_path / "b.sqlite").fermer()
    assert compte(alice)["moisPositions"] == 12


def test_mentions_lisibles_sans_compte(tmp_path, connecte):
    navigateur = connecte(tmp_path / "b.sqlite", mentions=Mentions("Camille Exemple", "retro@exemple.fr", "Hébergeur, 1 rue du Port"))
    navigateur.cookies.clear()
    assert navigateur.get("/api/mentions").json() == {
        "responsable": "Camille Exemple", "contact": "retro@exemple.fr", "hebergeur": "Hébergeur, 1 rue du Port",
    }
