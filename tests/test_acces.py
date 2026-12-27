"""Accès au site par le navigateur : cookies, sessions et refus par défaut."""

import os
import shutil
import sqlite3
from pathlib import Path

import pytest
from appareil import Appareil, b64
from conftest import Navigateur
from fastapi.testclient import TestClient

from retro.acces import FICHIERS_PUBLICS, PUBLIQUES
from retro.api import creer_api
from retro.base import Base
from retro.comptes import DUREE_CONFIRMATION, Comptes
from retro.defis import ESSAIS_MAXIMUM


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
    assert navigateur.get("/api/session").json() == {"connecte": False, "sansCodes": False, "aVerifier": False, "positions": None, "renault": None}
    appareil = navigateur.inscrire()
    assert navigateur.get("/api/session").json() == {"connecte": True, "sansCodes": True, "aVerifier": False, "positions": "sans_cle", "renault": None}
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


def preuves():
    return [b64(os.urandom(32)) for _ in range(10)]


def test_retrouver_son_compte_avec_un_code(navigateur, dossier):
    navigateur.inscrire()
    codes = preuves()
    assert navigateur.put("/api/codes", json={"preuves": codes}).status_code == 204
    assert navigateur.get("/api/session").json()["sansCodes"]  # pas encore mis en lieu sûr
    assert navigateur.post("/api/codes/gardes", json={"preuve": codes[0]}).status_code == 204
    assert not navigateur.get("/api/session").json()["sansCodes"]
    session = dict(navigateur.cookies)
    navigateur.cookies.clear()  # un autre appareil, sans passkey
    appareil = Appareil()
    options = navigateur.post("/api/recuperation/options", json={"preuve": codes[0]}).json()
    assert navigateur.post("/api/recuperation", json=appareil.creer(options)).status_code == 204
    compte = navigateur.get("/api/compte").json()
    assert (compte["codesRestants"], len(compte["passkeys"]), compte["confirme"]) == (9, 2, True)
    refus = navigateur.post("/api/recuperation/options", json={"preuve": codes[0]})
    assert refus.status_code == 403 and "déjà servi" in refus.json()["detail"]
    assert navigateur.get("/api/session").json()["aVerifier"]
    choix = {"compte": compte["identifiant"], "perdues": [compte["passkeys"][0]["id"]], "gardees": [compte["passkeys"][1]["id"]]}
    assert navigateur.post("/api/passkeys/verification", json=choix).status_code == 204
    assert not navigateur.get("/api/session").json()["aVerifier"] and len(navigateur.get("/api/compte").json()["passkeys"]) == 1
    navigateur.cookies = session
    assert navigateur.get("/api/compte").status_code == 401  # les autres appareils sont déconnectés


def test_trop_d_essais_de_codes(navigateur):
    for _ in range(ESSAIS_MAXIMUM):
        assert navigateur.post("/api/recuperation/options", json={"preuve": preuves()[0]}).status_code == 403
    assert navigateur.post("/api/recuperation/options", json={"preuve": preuves()[0]}).status_code == 429


def test_gerer_ses_passkeys(navigateur):
    navigateur.inscrire()
    options = navigateur.post("/api/passkeys/options").json()
    assert navigateur.post("/api/passkeys", json=Appareil().creer(options)).status_code == 204
    premiere, seconde = navigateur.get("/api/compte").json()["passkeys"]
    assert navigateur.patch(f"/api/passkeys/{seconde['id']}", json={"nom": "  Mon téléphone "}).status_code == 204
    assert navigateur.get("/api/compte").json()["passkeys"][1]["nom"] == "Mon téléphone"
    assert navigateur.patch(f"/api/passkeys/{seconde['id']}", json={"nom": "   "}).status_code == 422
    assert navigateur.delete(f"/api/passkeys/{seconde['id']}").status_code == 204
    assert navigateur.delete(f"/api/passkeys/{seconde['id']}").status_code == 404
    assert navigateur.delete(f"/api/passkeys/{premiere['id']}").status_code == 409


def test_passkey_redemandee_avant_chaque_changement(navigateur, avancer):
    appareil = navigateur.inscrire()
    avancer(DUREE_CONFIRMATION)
    changements = [
        ("POST", "/api/passkeys/options", None), ("PATCH", "/api/passkeys/1", {"nom": "x"}),
        ("DELETE", "/api/passkeys/1", None), ("PUT", "/api/codes", {"preuves": preuves()}),
    ]
    for methode, adresse, corps in changements:
        refus = navigateur.request(methode, adresse, json=corps)
        assert refus.status_code == 403 and "Confirmez" in refus.json()["detail"], adresse
    assert navigateur.get("/api/compte").json()["confirme"] is False
    options = navigateur.post("/api/connexion/options").json()
    assert len(options["allowCredentials"]) == 1  # seulement les passkeys de ce compte
    assert navigateur.post("/api/connexion", json=appareil.signer(options)).status_code == 204
    assert navigateur.put("/api/codes", json={"preuves": preuves()}).status_code == 204


@pytest.mark.parametrize("codes", [[], preuves()[:9], [*preuves(), *preuves()], [preuves()[0]] * 10, [*preuves()[:9], "AAA"]])
def test_codes_incomplets_ou_en_double_refuses(navigateur, codes):
    navigateur.inscrire()
    assert navigateur.put("/api/codes", json={"preuves": codes}).status_code == 422


def test_deconnexion_efface_ce_que_le_navigateur_garde(navigateur):
    reponse = navigateur.delete("/api/session")
    assert reponse.headers["clear-site-data"] == '"cache", "storage"'
    assert "clear-site-data" not in navigateur.get("/api/session").headers


def test_un_visiteur_peut_installer_l_application(tmp_path):
    """Le navigateur demande ces fichiers sans son cookie. Tous ceux de site/public sont publics, sauf le fond de carte."""
    dossier = Path(__file__).parent.parent / "site/public"
    fichiers = {f"/{f.relative_to(dossier).as_posix()}" for f in dossier.rglob("*") if f.is_file() and f.name != ".DS_Store"}
    fichiers = {f for f in fichiers if not f.startswith("/carte/")}
    assert fichiers == FICHIERS_PUBLICS
    (tmp_path / "index.html").touch()
    for nom in fichiers:
        (tmp_path / nom[1:]).parent.mkdir(exist_ok=True)
        shutil.copy(dossier / nom[1:], tmp_path / nom[1:])
    client = TestClient(creer_api(tmp_path / "b.sqlite", site=tmp_path), base_url="http://localhost:8000")
    for fichier in fichiers:
        assert client.get(fichier).status_code == 200, fichier
    assert client.get("/application.webmanifest").headers["content-type"] == "application/manifest+json"
    assert client.get("/sw.js").headers["content-type"].startswith("text/javascript")
    assert client.get("/icones/").status_code == client.get("/icones/../carte/fond.pmtiles").status_code == 401
