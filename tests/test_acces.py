"""Accès au site par le navigateur : cookies, sessions et refus par défaut."""

import sqlite3

import pytest
from appareil import Appareil
from conftest import Navigateur

from retro.acces import PUBLIQUES
from retro.base import Base
from retro.comptes import Comptes


@pytest.fixture
def dossier(tmp_path):
    (tmp_path / "dist/assets").mkdir(parents=True)
    (tmp_path / "dist/index.html").write_text("<title>Rétro</title>")
    (tmp_path / "dist/assets/app.js").write_text("export {}")
    (tmp_path / "carte").mkdir()
    (tmp_path / "carte/fond.pmtiles").write_text("carte de ma région")
    Base(tmp_path / "b.sqlite").fermer()
    return tmp_path


@pytest.fixture
def navigateur(dossier):
    return Navigateur(dossier / "b.sqlite", site=dossier / "dist", carte=dossier / "carte")


def test_inscription_deconnexion_puis_reconnexion(navigateur):
    assert navigateur.get("/api/session").json() == {"connecte": False, "inscriptionOuverte": True}
    appareil = navigateur.inscrire()
    assert navigateur.get("/api/session").json() == {"connecte": True, "inscriptionOuverte": False}
    assert navigateur.get("/api/vehicules").status_code == 200
    ancienne = dict(navigateur.cookies)
    assert navigateur.delete("/api/session").status_code == 204
    assert navigateur.get("/api/vehicules").status_code == 401
    navigateur.cookies = ancienne  # le cookie d'avant la déconnexion, par exemple copié par un autre
    assert navigateur.get("/api/vehicules").status_code == 401
    options = navigateur.post("/api/connexion/options").json()
    assert navigateur.post("/api/connexion", json=appareil.signer(options)).status_code == 204
    assert navigateur.get("/api/vehicules").status_code == 200


def test_se_reconnecter_ferme_la_session_precedente(navigateur):
    appareil = navigateur.inscrire()
    ancienne = dict(navigateur.cookies)
    options = navigateur.post("/api/connexion/options").json()
    navigateur.post("/api/connexion", json=appareil.signer(options))
    assert dict(navigateur.cookies) != ancienne
    navigateur.cookies = ancienne
    assert navigateur.get("/api/vehicules").status_code == 401


def test_sans_session_rien_n_est_lisible_hors_de_l_accueil(navigateur):
    # Toutes les routes de l'API, même futures ; le site et la carte, montés à part, sont testés plus bas
    adresses = navigateur.app.openapi()["paths"]
    assert "/api/vehicules" in adresses
    for adresse in {a.replace("{vehicule_id}", "1") for a in adresses} - PUBLIQUES:
        assert navigateur.get(adresse).status_code == 401, adresse
    assert navigateur.get("/").status_code == 200 and navigateur.get("/assets/app.js").status_code == 200


@pytest.mark.parametrize(
    "chemin",
    [
        "/carte/fond.pmtiles", "//carte/fond.pmtiles", "/%63arte/fond.pmtiles", "/carte/", "/assets/../carte/fond.pmtiles",
        "/assets/%2e%2e/carte/fond.pmtiles", "//api/vehicules", "/api/vehicules/", "/api//vehicules", "/api/session/",
        "/assets/../api/vehicules", "/assets/..%2f..%2fcarte/fond.pmtiles", "/index.html", "/API/vehicules",
    ],
)
@pytest.mark.parametrize("methode", ["GET", "HEAD", "OPTIONS"])
def test_ecriture_detournee_de_l_adresse_sans_donnee(navigateur, chemin, methode):
    reponse = navigateur.request(methode, f"http://localhost:8000{chemin}")
    assert reponse.status_code in (401, 404, 405) and "région" not in reponse.text


def test_cookies_inaccessibles_aux_scripts_et_aux_autres_sites(dossier):
    for origine, prefixe in {"http://localhost:8000": "", "https://retro.exemple.fr": "__Host-"}.items():
        navigateur = Navigateur(dossier / f"{len(prefixe)}.sqlite", origine=origine)
        reponse = navigateur.post("/api/inscription/options")
        fin = navigateur.post("/api/inscription", json=Appareil(origine).creer(reponse.json()))
        assert fin.status_code == 204
        for cookie in reponse.headers.get_list("set-cookie") + fin.headers.get_list("set-cookie"):
            attributs = {a.strip().lower() for a in cookie.split(";")[1:]}
            assert {"httponly", "samesite=strict", "path=/"} <= attributs, cookie
            # D'anciennes versions de Safari ignorent les cookies « Secure » de http://localhost
            assert ("secure" in attributs) == origine.startswith("https"), cookie
            assert cookie.startswith(f"{prefixe}retro-") and "domain" not in cookie.lower()


# Le deuxième est un autre programme sur le même ordinateur
@pytest.mark.parametrize("autre", ["https://pirate.exemple", "http://localhost:3000", "http://127.0.0.1:8000", "null", ""])
def test_demande_d_un_autre_site_refusee(navigateur, autre):
    navigateur.inscrire()
    entetes = {"Origin": autre}
    assert navigateur.delete("/api/session", headers=entetes).status_code == 403
    assert navigateur.post("/api/connexion/options", headers=entetes).status_code == 403
    assert navigateur.get("/api/vehicules").status_code == 200  # toujours connecté


@pytest.mark.parametrize("corps", [{}, {"id": 3}, {"id": "a", "rawId": "a", "type": "public-key", "response": {"userHandle": "é"}}])
def test_reponse_malformee_refusee_sans_detail(navigateur, corps, caplog):
    navigateur.inscrire()
    navigateur.post("/api/connexion/options")
    reponse = navigateur.post("/api/connexion", json=corps)
    assert reponse.status_code == 400 and "Traceback" not in caplog.text
    assert reponse.json() == {"detail": "Cette passkey n'a pas pu être vérifiée. Réessayez."}


def test_refus_explique(navigateur):
    navigateur.inscrire()
    assert navigateur.post("/api/inscription/options").status_code == 403
    inconnu = Appareil()
    inconnu.compte = b"x"
    options = navigateur.post("/api/connexion/options").json()
    reponse = navigateur.post("/api/connexion", json=inconnu.signer(options))
    assert reponse.status_code == 403 and "aucun compte" in reponse.json()["detail"]


def test_envoi_trop_gros_refuse(navigateur):
    assert navigateur.post("/api/connexion", json={"id": "a" * 100_000}).status_code == 413


def test_adresse_ip_renvoyee_vers_le_site(navigateur):
    # Les passkeys ne marchent pas sur 127.0.0.1
    for methode, chemin in [("GET", "/api/vehicules"), ("POST", "/api/inscription/options")]:
        reponse = navigateur.request(methode, chemin, headers={"Host": "127.0.0.1:8000"})
        assert (reponse.status_code, reponse.headers["location"]) == (303, "http://localhost:8000/")
        assert "set-cookie" not in reponse.headers


def test_demande_sans_provenance_refusee(navigateur):
    # Les navigateurs indiquent toujours la provenance d'un envoi
    del navigateur.headers["Origin"]
    assert navigateur.post("/api/connexion/options").status_code == 403


def test_refus_sans_session_jamais_garde_par_le_navigateur(navigateur):
    entetes = navigateur.get("/api/vehicules").headers
    assert entetes["cache-control"] == "no-store" and "default-src 'self'" in entetes["content-security-policy"]


def test_panne_de_la_base_distinguee_d_une_passkey_refusee(navigateur, monkeypatch):
    def en_panne(*_):
        raise sqlite3.OperationalError("database or disk is full")

    appareil = navigateur.inscrire()
    options = navigateur.post("/api/connexion/options").json()
    monkeypatch.setattr(Comptes, "_ouvrir_session", en_panne)
    reponse = navigateur.post("/api/connexion", json=appareil.signer(options))
    assert reponse.status_code == 500 and "passkey" not in reponse.text
