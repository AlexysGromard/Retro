from datetime import UTC, datetime

from fastapi.testclient import TestClient

from outils.exemple import remplir
from retro.api import creer_api
from retro.base import Base


def test_la_base_d_exemple_couvre_les_cas_du_site(tmp_path):
    base = Base(tmp_path / "b.sqlite")
    remplir(base, datetime.now(UTC))
    api = TestClient(creer_api(tmp_path / "b.sqlite"), base_url="http://127.0.0.1")
    clio, zoe, twingo = api.get("/api/vehicules").json()
    assert (clio["connecte"], zoe["connecte"], twingo["connecte"]) == (True, True, False)
    assert api.get(f"/api/vehicules/{clio['id']}/etat").json()["position"]
    etat = api.get(f"/api/vehicules/{zoe['id']}/etat").json()
    assert etat["kilometrage"] and not etat["position"] and etat["carburantL"] is None
    paliers = api.get(f"/api/vehicules/{clio['id']}/kilometrage").json()
    assert [p["kilometrage"] for p in paliers] == sorted({p["kilometrage"] for p in paliers})
    # De quoi afficher des trajets : la voiture change de place et son compteur avance
    releves = api.get(f"/api/vehicules/{clio['id']}/releves", params={"depuis": "2020-01-01T00:00:00Z"}).json()
    assert releves == sorted(releves, key=lambda r: r["depuis"])
    assert len({r["position"]["latitude"] for r in releves[-6:]}) == 3
    base.fermer()
