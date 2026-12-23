"""Le site construit et le fond de carte, servis à la même adresse que l'API."""

import os

import pytest
from fastapi.testclient import TestClient

from retro import api
from retro.api import creer_api

CARTE = bytes(range(256)) * 400


@pytest.fixture
def dossier(tmp_path):
    (tmp_path / "dist/assets").mkdir(parents=True)
    (tmp_path / "dist/index.html").write_text("<!doctype html><title>Rétro</title>")
    (tmp_path / "dist/assets/app.js").write_text("export {}")
    (tmp_path / "carte").mkdir()
    (tmp_path / "carte/fond.pmtiles").write_bytes(CARTE)
    (tmp_path / "renault.json").write_text("jeton secret")
    return tmp_path


def client(dossier):
    return TestClient(
        creer_api(dossier / "b.sqlite", site=dossier / "dist", carte=dossier / "carte"), base_url="http://localhost:8000"
    )


def test_site_et_api_a_la_meme_adresse(dossier):
    site = client(dossier)
    page = site.get("/")
    assert page.status_code == 200 and "<title>Rétro</title>" in page.text
    assert site.get("/assets/app.js").headers["content-type"].startswith("text/javascript")
    assert site.get("/api/inconnu").status_code == 404


def test_carte_lue_par_morceaux(dossier):
    # Le fond de carte pèse jusqu'à plusieurs Go : le navigateur n'en demande que des extraits
    reponse = client(dossier).get("/carte/fond.pmtiles", headers={"Range": "bytes=300-1299"})
    assert reponse.status_code == 206
    assert reponse.content == CARTE[300:1300]
    assert reponse.headers["content-range"] == f"bytes 300-1299/{len(CARTE)}"


def test_page_protegee_et_toujours_a_jour(dossier):
    reponse = client(dossier).get("/")
    politique = reponse.headers["content-security-policy"]
    assert "default-src 'self'" in politique and "frame-ancestors 'none'" in politique
    assert reponse.headers["cache-control"] == "no-cache"  # une nouvelle version s'affiche dès le rechargement


@pytest.mark.parametrize(
    "chemin",
    ["/../renault.json", "/%2e%2e/renault.json", "/carte/%2e%2e/renault.json", "/carte/..%2frenault.json", "/carte//etc/passwd"],
)
def test_aucun_fichier_hors_du_site(dossier, chemin):
    reponse = client(dossier).get(chemin)
    assert reponse.status_code == 404 and "secret" not in reponse.text


def test_site_refuse_un_autre_nom_d_hote(dossier):
    assert client(dossier).get("/", headers={"Host": "exemple.fr"}).status_code == 400


def test_site_pas_encore_construit_explique(tmp_path):
    reponse = client(tmp_path).get("/")
    assert reponse.status_code == 503 and "npm run build" in reponse.text
    assert client(tmp_path).get("/carte/fond.pmtiles").status_code == 404


def test_site_modifie_depuis_sa_construction_signale(dossier, monkeypatch, caplog):
    for nom, chemin in {"DOSSIER_SITE": dossier, "PAGES": dossier / "dist", "CARTE": dossier / "carte"}.items():
        monkeypatch.setattr(api, nom, chemin)
    (dossier / "src").mkdir()
    (dossier / "src/page.tsx").touch()
    (dossier / "src/.#page.tsx").symlink_to("absent")  # un éditeur peut laisser un lien vers rien
    os.utime(dossier / "dist/index.html", (2**32, 2**32))
    api.signaler_les_manques()
    assert caplog.text == ""
    os.utime(dossier / "dist/index.html", (0, 0))
    api.signaler_les_manques()
    assert "npm run build" in caplog.text
