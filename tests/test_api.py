import pytest

from retro.base import Base, Etat

VIN = "VF1ATEST000001234"


@pytest.fixture
def base(tmp_path):
    base = Base(tmp_path / "b.sqlite")
    yield base
    base.fermer()


@pytest.fixture
def api(tmp_path, connecte):
    return connecte(tmp_path / "b.sqlite")


def clio(base):
    return base.vehicule(1, VIN, "Clio", "CL61VP", "GASLN", "2026-12-01T08:00:00+00:00")


def test_vehicules_sans_vin_et_non_connecte_signale(base, api):
    base.noter_transmet(base.vehicule(1, "VF1BTEST000004321", "Twingo", None, None, "2026-12-01T08:00:00+00:00"), False)
    identifiant = clio(base)
    base.enregistrer(identifiant, Etat(kilometrage=100), "2026-12-01T08:00:00+00:00")
    reponse = api.get("/api/vehicules")
    assert reponse.json() == [
        {"id": 2, "modele": "Clio", "connecte": True, "image": False},
        {"id": 1, "modele": "Twingo", "connecte": False, "image": False},
    ]
    assert reponse.headers["cache-control"] == "no-store"


def test_image_de_la_voiture(base, api):
    identifiant = clio(base)
    base.vehicule(1, "VF1BTEST000004321", "Zoé", None, None, "2026-12-01T08:00:00+00:00")
    assert api.get(f"/api/vehicules/{identifiant}/image").status_code == 404
    base.enregistrer_image(identifiant, "adresse-chez-renault", b"\x89PNG")
    assert [v["image"] for v in api.get("/api/vehicules").json()] == [True, False]
    reponse = api.get(f"/api/vehicules/{identifiant}/image")
    assert (reponse.status_code, reponse.content) == (200, b"\x89PNG")
    entetes = reponse.headers
    assert (entetes["content-type"], entetes["cache-control"], entetes["x-content-type-options"]) == ("image/png", "no-store", "nosniff")


def test_etat_reprend_la_derniere_valeur_connue(base, api):
    identifiant = clio(base)
    complet = Etat(100, 47.2, -1.5, "2026-12-01T07:55:00Z", 400, 30)
    base.enregistrer(identifiant, complet, "2026-12-01T08:00:00+00:00")
    base.enregistrer(identifiant, complet, "2026-12-01T08:10:00+00:00")
    # Relevé partiel : la position n'a pas pu être lue
    base.enregistrer(identifiant, Etat(kilometrage=112, autonomie=390, carburant=29), "2026-12-01T09:00:00+00:00")
    etat = api.get(f"/api/vehicules/{identifiant}/etat").json()
    assert etat | {"position": api.en_clair(identifiant, etat["position"])} == {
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
    assert api.en_clair(identifiant, etat["position"]) == {"latitude": 48.0, "longitude": -1.6, "transmiseLe": None}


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


def test_releves_d_une_periode_avec_celui_d_avant(base, api):
    identifiant = clio(base)
    autre = base.vehicule(1, "VF1BTEST000004321", "Zoé", None, None, "2026-12-01T08:00:00+00:00")
    for jour in (1, 2, 3, 4):
        base.enregistrer(autre, Etat(900 + jour), f"2026-12-0{jour}T07:00:00+00:00")
        base.enregistrer(identifiant, Etat(100 + jour), f"2026-12-0{jour}T08:00:00+00:00")
    base.enregistrer(identifiant, Etat(latitude=47.2, longitude=-1.5, position_le="2026-12-05T07:55:00Z"), "2026-12-05T08:00:00+00:00")
    base.enregistrer(identifiant, Etat(latitude=47.2, longitude=-1.5, position_le="2026-12-05T07:55:00Z"), "2026-12-05T09:00:00+00:00")

    def lire(**periode):
        reponse = api.get(f"/api/vehicules/{identifiant}/releves", params=periode)
        assert reponse.status_code == 200 and VIN not in reponse.text
        return reponse.json()

    # Le relevé du 2 est antérieur à la période : il donne le point de départ du premier trajet
    assert [r["kilometrage"] for r in lire(depuis="2026-12-03T00:00:00Z")] == [102, 103, 104, None]
    # Bornes incluses, quel que soit leur fuseau horaire
    assert [r["kilometrage"] for r in lire(depuis="2026-12-03T09:00:00+01:00", jusqua="2026-12-04T09:00:00+01:00")] == [103, 104, None]
    assert len(lire(depuis="2020-01-01T00:00:00Z")) == 5
    *_, dernier = lire(depuis="2027-01-01T00:00:00Z")
    assert [dernier | {"position": api.en_clair(identifiant, dernier["position"])}] == [
        {
            "depuis": "2026-12-05T08:00:00Z",
            "jusqua": "2026-12-05T09:00:00Z",
            "kilometrage": None,
            "autonomieKm": None,
            "carburantL": None,
            "position": {"latitude": 47.2, "longitude": -1.5, "transmiseLe": "2026-12-05T07:55:00Z"},
        }
    ]


def test_releves_avec_l_autonomie_et_le_carburant(base, api):
    identifiant = clio(base)
    base.enregistrer(identifiant, Etat(100, autonomie=540, carburant=30.5), "2026-12-01T08:00:00+00:00")
    (lu,) = api.get(f"/api/vehicules/{identifiant}/releves", params={"depuis": "2026-12-01T00:00:00Z"}).json()
    assert (lu["autonomieKm"], lu["carburantL"]) == (540, 30.5)


@pytest.mark.parametrize("depuis", ["", "hier", "2026-12-01T00:00:00", "0001-01-01T00:00:00+05:00", "' OR 1=1 --"])
def test_releves_refuse_une_date_inutilisable(base, api, depuis):
    identifiant = clio(base)
    assert api.get(f"/api/vehicules/{identifiant}/releves", params={"depuis": depuis}).status_code == 422


def test_releves_encadres_par_ce_que_l_on_sait_avant_et_apres(base, api):
    """Sans le compteur et la position d'avant et d'après, un trajet au bord d'une coupure ne se retrouve pas."""
    identifiant = clio(base)
    lieu = {"latitude": 47.2, "longitude": -1.5}
    for jour, etat in enumerate(
        [
            Etat(100, **lieu),  # trop ancien
            Etat(**lieu, position_le="2026-12-02T07:00:00Z"),  # dernière position
            Etat(103),  # dernier compteur
            Etat(0, autonomie=400),  # dernier relevé : zéro est une valeur manquante
            Etat(105),  # la période
            Etat(0, autonomie=300),
            Etat(107),
            Etat(**lieu, position_le="2026-12-08T07:00:00Z"),
            Etat(109, **lieu),  # trop récent
        ],
        start=1,
    ):
        base.enregistrer(identifiant, etat, f"2026-12-0{jour}T08:00:00+00:00")
    lus = api.get(f"/api/vehicules/{identifiant}/releves", params={"depuis": "2026-12-05T00:00:00Z", "jusqua": "2026-12-06T00:00:00Z"}).json()
    assert [r["depuis"][8:10] for r in lus] == ["02", "03", "04", "05", "06", "07", "08"]
    ensuite = api.get(f"/api/vehicules/{identifiant}/releves", params={"depuis": "2026-12-05T00:00:00Z"}).json()
    assert [r["depuis"][8:10] for r in ensuite] == ["02", "03", "04", "05", "06", "07", "08", "09"]


@pytest.mark.parametrize("donnee", ["etat", "kilometrage", "releves?depuis=2026-12-01T00:00:00Z", "image"])
def test_vehicule_inconnu(base, api, donnee):
    assert api.get(f"/api/vehicules/99/{donnee}").status_code == 404
    assert api.get(f"/api/vehicules/{2**63}/{donnee}").status_code == 422  # trop grand pour SQLite


@pytest.mark.parametrize("date", ["", "inconnue", "2026-12-01T07:55:00"])
def test_date_de_position_inutilisable_ignoree(base, api, date):
    identifiant = clio(base)
    base.enregistrer(identifiant, Etat(100, 47.2, -1.5, date), "2026-12-01T08:00:00+00:00")
    assert api.en_clair(identifiant, api.get(f"/api/vehicules/{identifiant}/etat").json()["position"]) == {
        "latitude": 47.2,
        "longitude": -1.5,
        "transmiseLe": None,
    }


def test_aucune_voiture_avant_la_connexion_a_renault(api):
    assert api.get("/api/vehicules").json() == []


def test_base_corrompue_signalee(api, tmp_path, caplog):
    (tmp_path / "b.sqlite").write_bytes(b"pas une base" * 500)
    assert api.get("/api/vehicules").status_code == 500
    assert "Base illisible" in caplog.text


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


def test_zones_de_carte_regardees_pas_gardees_par_le_navigateur(tmp_path, connecte):
    """Les morceaux du fond de carte demandés disent où va la voiture. Les icônes et les polices, non."""
    (tmp_path / "carte").mkdir()
    (tmp_path / "carte" / "fond.pmtiles").write_bytes(b"0123456789")
    (tmp_path / "carte" / "police.pbf").write_bytes(b"x")
    client = connecte(tmp_path / "b.sqlite", carte=tmp_path / "carte")
    morceau = client.get("/carte/fond.pmtiles", headers={"range": "bytes=2-4"})
    assert (morceau.status_code, morceau.content, morceau.headers["cache-control"]) == (206, b"234", "no-store")
    assert client.get("/carte/police.pbf").headers["cache-control"] == "no-cache"
