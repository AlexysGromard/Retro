import pytest
from fastapi.testclient import TestClient

from retro.api import creer_api
from retro.base import Base, Etat

VIN = "VF1ATEST000001234"


@pytest.fixture
def base(tmp_path):
    base = Base(tmp_path / "b.sqlite")
    yield base
    base.fermer()


@pytest.fixture
def api(tmp_path):
    # Même nom d'hôte qu'un navigateur ouvert sur cet ordinateur
    return TestClient(creer_api(tmp_path / "b.sqlite"), base_url="http://127.0.0.1:8000")


def clio(base):
    return base.vehicule(VIN, "Clio", "CL61VP", "GASLN", "2026-12-01T08:00:00+00:00")


def test_vehicules_sans_vin_et_non_connecte_signale(base, api):
    base.vehicule("VF1BTEST000004321", "Twingo", None, None, "2026-12-01T08:00:00+00:00")
    identifiant = clio(base)
    base.enregistrer(identifiant, Etat(kilometrage=100), "2026-12-01T08:00:00+00:00")
    reponse = api.get("/api/vehicules")
    assert reponse.json() == [
        {"id": 2, "modele": "Clio", "connecte": True},
        {"id": 1, "modele": "Twingo", "connecte": False},
    ]
    assert reponse.headers["cache-control"] == "no-store"


def test_etat_reprend_la_derniere_valeur_connue(base, api):
    identifiant = clio(base)
    complet = Etat(100, 47.2, -1.5, "2026-12-01T07:55:00Z", 400, 30)
    base.enregistrer(identifiant, complet, "2026-12-01T08:00:00+00:00")
    base.enregistrer(identifiant, complet, "2026-12-01T08:10:00+00:00")
    # Relevé partiel : la position n'a pas pu être lue
    base.enregistrer(identifiant, Etat(kilometrage=112, autonomie=390, carburant=29), "2026-12-01T09:00:00+00:00")
    assert api.get(f"/api/vehicules/{identifiant}/etat").json() == {
        "releveLe": "2026-12-01T09:00:00Z",
        "kilometrage": 112,
        "autonomieKm": 390,
        "carburantL": 29,
        "position": {"latitude": 47.2, "longitude": -1.5, "transmiseLe": "2026-12-01T07:55:00Z"},
    }
    # Relevé partiel : seule la position a pu être lue
    base.enregistrer(identifiant, Etat(latitude=48.0, longitude=-1.6), "2026-12-01T10:00:00+00:00")
    etat = api.get(f"/api/vehicules/{identifiant}/etat").json()
    assert (etat["kilometrage"], etat["releveLe"]) == (112, "2026-12-01T09:00:00Z")
    assert etat["position"] == {"latitude": 48.0, "longitude": -1.6, "transmiseLe": None}


def test_etat_vide_sans_releve(base, api):
    assert api.get(f"/api/vehicules/{clio(base)}/etat").json() is None


def test_kilometrage_regroupe_par_palier(base, api):
    identifiant = clio(base)
    base.enregistrer(identifiant, Etat(kilometrage=100, carburant=30), "2026-12-01T08:00:00+00:00")
    base.enregistrer(identifiant, Etat(kilometrage=100, carburant=29), "2026-12-02T08:00:00+00:00")
    base.enregistrer(identifiant, Etat(latitude=47.2, longitude=-1.5), "2026-12-02T09:00:00+00:00")
    base.enregistrer(identifiant, Etat(kilometrage=112), "2026-12-03T08:00:00+00:00")
    assert api.get(f"/api/vehicules/{identifiant}/kilometrage").json() == [
        {"kilometrage": 100, "depuis": "2026-12-01T08:00:00Z", "jusqua": "2026-12-02T08:00:00Z"},
        {"kilometrage": 112, "depuis": "2026-12-03T08:00:00Z", "jusqua": "2026-12-03T08:00:00Z"},
    ]


@pytest.mark.parametrize("donnee", ["etat", "kilometrage"])
def test_vehicule_inconnu(base, api, donnee):
    assert api.get(f"/api/vehicules/99/{donnee}").status_code == 404
    assert api.get(f"/api/vehicules/{2**63}/{donnee}").status_code == 422  # trop grand pour SQLite


@pytest.mark.parametrize("date", ["", "inconnue", "2026-12-01T07:55:00"])
def test_date_de_position_inutilisable_ignoree(base, api, date):
    identifiant = clio(base)
    base.enregistrer(identifiant, Etat(100, 47.2, -1.5, date), "2026-12-01T08:00:00+00:00")
    assert api.get(f"/api/vehicules/{identifiant}/etat").json()["position"] == {
        "latitude": 47.2,
        "longitude": -1.5,
        "transmiseLe": None,
    }


def test_base_absente_expliquee_et_non_creee(api, tmp_path):
    reponse = api.get("/api/vehicules")
    assert reponse.status_code == 503 and "collecteur" in reponse.json()["detail"]
    assert not (tmp_path / "b.sqlite").exists()


def test_base_corrompue_signalee(api, tmp_path):
    (tmp_path / "b.sqlite").write_bytes(b"pas une base" * 500)
    assert api.get("/api/vehicules").status_code == 503


def test_base_vide(base, api):
    assert api.get("/api/vehicules").json() == []


def test_autre_nom_d_hote_refuse(base, api):
    assert api.get("/api/vehicules", headers={"Host": "exemple.fr"}).status_code == 400


def test_aucune_origine_externe_autorisee(base, api):
    reponse = api.get("/api/vehicules", headers={"Origin": "https://exemple.fr"})
    assert "access-control-allow-origin" not in reponse.headers
    assert reponse.headers["cross-origin-resource-policy"] == "same-origin"


def test_lecture_seule(base, api):
    identifiant = clio(base)
    for methode in ("post", "put", "patch", "delete"):
        assert getattr(api, methode)(f"/api/vehicules/{identifiant}/etat").status_code == 405
