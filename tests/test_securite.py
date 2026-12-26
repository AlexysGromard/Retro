"""Contrôles sur toutes les adresses de l'API à la fois (docs/securite.md). Une adresse ajoutée sans y être décrite fait échouer les tests."""

import sqlite3
from contextlib import closing

import cbor2
import pytest
from appareil import Appareil, b64
from fastapi.testclient import TestClient
from faux_renault import CODE, MOT_DE_PASSE, personne, voiture
from proprietaire import Proprietaire
from renault_api import const

from retro.acces import PUBLIQUES
from retro.base import Base, Etat
from retro.coffre import Coffre
from retro.comptes import PASSKEYS_MAXIMUM, Comptes
from retro.defis import DEFIS_MAXIMUM, DEMANDES_MAXIMUM, DEMANDES_PAR_RESEAU, DUREE_DEFI, DUREE_ESSAIS, ESSAIS_MAXIMUM, Essais, Refus
from retro.positions import TAILLE_CORRECTION

VIN, QUAND = "VF1ATEST000001234", "2026-12-20T08:07:06+00:00"
PREUVES = [b64(bytes([i]) * 32) for i in range(10)]
AUTRES_PREUVES = [b64(bytes([100 + i]) * 32) for i in range(10)]


@pytest.fixture
def chemin(tmp_path):
    Base(tmp_path / "b.sqlite").fermer()
    Coffre(tmp_path / "b.sqlite", tmp_path / "cles").preparer()
    return tmp_path / "b.sqlite"


def adresses(navigateur):
    toutes = {(methode.upper(), adresse) for adresse, methodes in navigateur.app.openapi()["paths"].items() for methode in methodes}
    return toutes - {("GET", "/")}  # message fixe, présent seulement quand le site n'est pas construit


@pytest.fixture
def alice(chemin, connecte, renault):
    """Compte rempli : deux passkeys, des codes, une voiture relevée, un accès My Renault et une reconnexion en attente d'un code."""
    with connecte(chemin) as alice:
        assert alice.put("/api/codes", json={"preuves": PREUVES}).status_code == 204
        renault.comptes["alice@exemple.fr"] = personne(voiture(VIN))
        identifiants = {"identifiant": "alice@exemple.fr", "motDePasse": MOT_DE_PASSE}
        assert alice.post("/api/renault/connexion", json=identifiants).json()["statut"] == "active"
        renault.comptes["alice@exemple.fr"] = personne(voiture(VIN), adresses=["a***@exemple.fr"])
        assert alice.post("/api/renault/connexion", json=identifiants).json()["adresses"] == ["a***@exemple.fr"]
        alice.identifiant = alice.get("/api/compte").json()["identifiant"]
        base = Base(chemin)
        alice.voiture = base.vehicule(base.utilisateurs()[alice.identifiant], VIN, "Clio d'Alice", None, None, QUAND)
        base.enregistrer(alice.voiture, Etat(5689.25, 47.2, -1.5, QUAND, 412.5, 31.5), QUAND)
        alice.correction = b64(b"c" * TAILLE_CORRECTION)
        assert alice.put(f"/api/vehicules/{alice.voiture}/pleins", json={"vuLe": QUAND, "chiffree": alice.correction}).status_code == 204
        assert alice.put(f"/api/vehicules/{alice.voiture}/carburant", json={"carburant": "SP98"}).status_code == 204
        base.enregistrer_image(alice.voiture, "adresse", b"image de la voiture d'Alice")
        assert alice.post(f"/api/vehicules/{alice.voiture}/commandes", json={"commande": "klaxon"}).status_code == 202
        base.fermer()
        yield alice


def contenu(chemin, identifiant):
    """Tout ce que la base garde pour ce compte."""
    with closing(sqlite3.connect(chemin)) as cnx:
        (compte,) = cnx.execute("SELECT id FROM utilisateurs WHERE identifiant = ?", (identifiant,)).fetchone()
        tables = {"utilisateurs": "id = :c", "releves": "vehicule_id IN (SELECT id FROM vehicules WHERE utilisateur_id = :c)"}
        tables |= {"images": tables["releves"], "pleins": tables["releves"], "commandes": tables["releves"], "fermetures": "compte = :i"}
        tables |= dict.fromkeys(["passkeys", "codes_recuperation", "sessions", "vehicules", "connexions_renault"], "utilisateur_id = :c")
        toutes = {nom for nom, in cnx.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}
        assert toutes - set(tables) == {"cle_publique", "positions_en_clair"}, "table à ajouter à ce contrôle"
        return {t: cnx.execute(f"SELECT * FROM {t} WHERE {ou}", {"c": compte, "i": identifiant}).fetchall() for t, ou in tables.items()}


def attaques(alice, passkey, cle):
    """Pour chaque adresse, une demande bien formée qui vise Alice, et les réponses acceptables pour quelqu'un d'autre."""
    depart = {"compte": alice.identifiant, "fermerSessions": True}
    voiture = f"/api/vehicules/{alice.voiture}"
    return {
        ("GET", "/api/mentions"): (None, None, {200}),
        ("GET", "/api/session"): (None, None, {200}),
        ("GET", "/api/compte"): (None, None, {200}),
        ("PUT", "/api/compte/conservation"): (None, {"compte": alice.identifiant, "affichee": 12, "mois": 1}, {409}),
        ("POST", "/api/compte/suppression"): (None, depart, {409}),
        ("POST", "/api/connexion/options"): (None, None, {200}),
        ("POST", "/api/connexion"): (None, {"id": cle, "rawId": cle, "type": "public-key", "response": {}}, {400}),
        ("POST", "/api/inscription/options"): (None, None, {200}),
        ("POST", "/api/inscription"): (None, {"id": cle, "rawId": cle, "type": "public-key", "response": {}}, {400}),
        ("POST", "/api/recuperation/options"): (None, {"preuve": AUTRES_PREUVES[0]}, {403}),
        ("POST", "/api/recuperation"): (None, {"id": cle, "rawId": cle, "type": "public-key", "response": {}}, {403}),
        ("POST", "/api/passkeys/options"): (None, None, {200}),
        ("POST", "/api/passkeys"): (None, {"id": cle, "rawId": cle, "type": "public-key", "response": {}}, {400}),
        ("PATCH", "/api/passkeys/{passkey}"): (f"/api/passkeys/{passkey}", {"nom": "Volée"}, {404}),
        ("DELETE", "/api/passkeys/{passkey}"): (f"/api/passkeys/{passkey}", None, {404}),
        ("POST", "/api/passkeys/verification"): (None, {"compte": alice.identifiant, "perdues": [passkey], "gardees": []}, {409}),
        ("PUT", "/api/codes"): (None, {"preuves": AUTRES_PREUVES}, {204}),
        ("POST", "/api/codes/gardes"): (None, {"preuve": PREUVES[0]}, {409}),
        ("GET", "/api/cle"): (None, None, {200}),
        ("PUT", "/api/cle"): (None, alice.proprietaire.protection() | {"passkey": cle}, {409}),
        ("POST", "/api/cle/code"): (None, {"preuve": PREUVES[0]}, {403}),
        ("GET", "/api/renault"): (None, None, {200}),
        ("POST", "/api/renault/connexion"): (None, {"identifiant": "bob@exemple.fr", "motDePasse": "faux"}, {403}),
        ("DELETE", "/api/renault/connexion"): (None, None, {200}),
        ("POST", "/api/renault/adresse"): (None, {"numero": 0}, {409}),
        ("POST", "/api/renault/code"): (None, {"code": CODE}, {409}),
        ("POST", "/api/renault/deconnexion"): (None, depart, {409}),
        ("PUT", "/api/renault/suivis"): (None, {"compte": alice.identifiant, "vehicules": [alice.voiture]}, {409}),
        ("GET", "/api/vehicules"): (None, None, {200}),
        ("GET", "/api/vehicules/{vehicule_id}/image"): (voiture + "/image", None, {404}),
        ("GET", "/api/vehicules/{vehicule_id}/etat"): (voiture + "/etat", None, {404}),
        ("GET", "/api/vehicules/{vehicule_id}/kilometrage"): (voiture + "/kilometrage", None, {404}),
        ("GET", "/api/vehicules/{vehicule_id}/releves"): (voiture + "/releves?depuis=2026-01-01T00:00:00Z", None, {404}),
        ("GET", "/api/vehicules/{vehicule_id}/reservoir"): (voiture + "/reservoir", None, {404}),
        ("PUT", "/api/vehicules/{vehicule_id}/carburant"): (voiture + "/carburant", {"carburant": "E10"}, {404}),
        ("PUT", "/api/vehicules/{vehicule_id}/pleins"): (voiture + "/pleins", {"vuLe": QUAND, "chiffree": None}, {404}),
        ("GET", "/api/vehicules/{vehicule_id}/commandes"): (voiture + "/commandes", None, {404}),
        ("POST", "/api/vehicules/{vehicule_id}/commandes"): (voiture + "/commandes", {"commande": "phares"}, {404}),
        ("GET", "/api/prix/stations"): (None, None, {404}),
        ("GET", "/api/prix/{jour}/{carburant}"): ("/api/prix/2026-12-20/E10", None, {404}),
        ("DELETE", "/api/session"): (None, None, {204}),  # en dernier : ferme la session
    }


def test_rien_a_lire_ni_a_changer_chez_un_autre(chemin, alice):
    avant = contenu(chemin, alice.identifiant)
    assert all(avant[t] for t in avant if t != "fermetures")  # sinon, ce test ne prouverait rien
    passkey, _, identifiant_cle, publique, *_ = avant["passkeys"][0]
    position = avant["releves"][0][5]
    secrets = [alice.identifiant, b64(identifiant_cle), b64(publique), b64(position), b64(alice.proprietaire.publique), VIN,
               "Alice", "a***@exemple.fr", "5689.25", "412.5", "31.5", QUAND[:16], alice.correction, "SP98", *PREUVES]
    demandes = attaques(alice, passkey, b64(identifiant_cle))
    assert set(demandes) == adresses(alice), "adresse à décrire dans attaques()"
    # Bob utilise le même site : ce qui est gardé en mémoire, comme la connexion en attente, est aussi à sa portée
    cookies, bob = dict(alice.cookies), alice
    bob.cookies.clear()
    bob.inscrire(proprietaire=Proprietaire())
    for (methode, adresse), (precise, corps, acceptables) in demandes.items():
        reponse = bob.request(methode, precise or adresse, json=corps)
        assert reponse.status_code in acceptables, (methode, adresse, reponse.status_code, reponse.text)
        recu = reponse.text + str(dict(reponse.headers))
        assert not [s for s in secrets if s in recu], (methode, adresse)
        assert contenu(chemin, alice.identifiant) == avant, (methode, adresse)
    alice.cookies = cookies
    # La connexion qu'Alice avait commencée est toujours la sienne
    assert alice.post("/api/renault/code", json={"code": CODE}).json()["statut"] == "active"


def test_rien_sans_session_ni_depuis_un_autre_site(chemin, alice):
    avant, toutes = contenu(chemin, alice.identifiant), adresses(alice)
    concrete = lambda adresse: adresse.format(
        vehicule_id=alice.voiture, passkey=avant["passkeys"][0][0], jour="2026-12-20", carburant="E10"
    ) if "{" in adresse else adresse  # noqa: E731
    envois = {(m, a) for m, a in toutes if m != "GET"}
    for methode, adresse in envois:
        reponse = alice.request(methode, concrete(adresse), json={}, headers={"Origin": "https://pirate.exemple"})
        assert reponse.status_code == 403 and "autre site" in reponse.text, (methode, adresse)
    cookies = dict(alice.cookies)
    alice.cookies.clear()
    for methode, adresse in toutes:
        if adresse not in PUBLIQUES:
            assert alice.request(methode, concrete(adresse), json={}).status_code == 401, (methode, adresse)
    alice.cookies = cookies
    assert contenu(chemin, alice.identifiant) == avant


@pytest.mark.parametrize("origine", ["http://localhost:8000", "https://retro.exemple.fr"])
def test_en_tetes_sur_toutes_les_reponses(tmp_path, connecte, origine):
    """Y compris les refus, qui sont écrits à d'autres endroits du code."""
    (tmp_path / "site").mkdir()
    (tmp_path / "site" / "index.html").write_text("<!doctype html>")
    with connecte(tmp_path / "b.sqlite", origine=origine, site=tmp_path / "site") as site:
        reponses = {
            200: site.get("/"),
            204: site.put("/api/codes", json={"preuves": PREUVES}),
            303: site.get("/", headers={"Host": "127.0.0.1"}) if origine.startswith("http:") else None,
            400: site.get("/", headers={"Host": "pirate.exemple"}),
            403: site.put("/api/codes", headers={"Origin": "https://pirate.exemple"}),
            404: site.get("/api/inconnue"),
            413: site.post("/api/connexion", json={"id": "a" * 100_000}),
            422: site.put("/api/codes", json={}),
        }
        site.cookies.clear()
        reponses[401] = site.get("/api/compte")
        (tmp_path / "b.sqlite").write_bytes(b"illisible" * 1000)
        site.cookies.set("__Host-retro-session" if origine.startswith("https:") else "retro-session", "x")
        reponses[500] = site.get("/api/compte")
    for statut, reponse in reponses.items():
        if reponse is None:
            continue
        assert reponse.status_code == statut
        entetes = reponse.headers
        assert "frame-ancestors 'none'" in entetes["content-security-policy"] and "default-src 'self'" in entetes["content-security-policy"], statut
        assert (entetes["x-content-type-options"], entetes["cross-origin-resource-policy"]) == ("nosniff", "same-origin"), statut
        assert entetes["cache-control"] == ("no-store" if "/api/" in str(reponse.request.url) else "no-cache"), statut
        # Le navigateur n'accepte plus que HTTPS (ENF-07) ; sur localhost, il bloquerait les autres programmes de l'ordinateur
        assert entetes.get("strict-transport-security") == ("max-age=31536000" if origine.startswith("https:") else None), statut
        assert "access-control-allow-origin" not in entetes and "server" not in entetes, statut


def test_un_robot_n_empeche_pas_les_autres_de_se_connecter(chemin, connecte, avancer):
    """Les demandes gardées en mémoire sont limitées : sans frein par adresse, un robot effacerait celles des autres."""
    with connecte(chemin) as site:
        def demander(adresse, chemin="connexion"):
            robot = TestClient(site.app, base_url=site.origine, headers={"Origin": site.origine}, client=(adresse, 1))
            robot.cookies = dict(site.cookies) if chemin == "passkeys" else {}
            return robot.post(f"/api/{chemin}/options", json={"preuve": PREUVES[0]}).status_code

        assert {demander("198.51.100.1", c) for c in ["connexion", "inscription"] * (DEMANDES_MAXIMUM // 2)} == {200}
        assert {demander("198.51.100.1", c) for c in ("connexion", "inscription", "recuperation", "passkeys")} == {429}
        assert demander("198.51.100.2") == 200
        # Un abonné à Internet choisit librement la fin de son adresse IPv6
        assert {demander(f"2001:db8:1:1::{i:x}") for i in range(DEMANDES_MAXIMUM)} == {200}
        assert demander("2001:db8:1:1:ffff::1") == 429
        assert demander("2001:db8:1:2::1") == 200
        # Ni une bonne part de son début : certains fournisseurs en donnent 65 536 fois plus
        assert 429 in {demander(f"2001:db8:9:{i:x}::1") for i in range(DEMANDES_PAR_RESEAU + 1)}
        assert len(site.app.state.connexions.comptes.defis.gardes) < DEFIS_MAXIMUM
        assert demander("2001:db8:a::1") == 200
        # Certains serveurs web écrivent ainsi les adresses IPv4 : elles restent séparées
        assert demander("::ffff:198.51.100.1") == 429 and demander("::ffff:198.51.100.3") == 200
        avancer(DUREE_DEFI + 1)
        assert demander("198.51.100.1") == 200


def test_adresses_des_visiteurs_oubliees(chemin, avancer):
    comptes = Comptes(chemin, "http://localhost:8000")
    compteurs = (comptes.essais, comptes.demandes, comptes.demandes_reseau)
    for compteur in compteurs:
        compteur.noter("198.51.100.1")
    avancer(DUREE_ESSAIS + 1)
    comptes.effacer_perime()
    assert [c.dates for c in compteurs] == [{}, {}, {}]


def test_le_frein_ne_parcourt_pas_tous_les_visiteurs():
    """Sinon, un robot aux nombreuses adresses rendrait chaque demande des autres plus lente."""

    class Dates(dict):
        def items(self):
            raise AssertionError("toutes les adresses sont parcourues")

    essais = Essais()
    essais.dates = Dates()
    for _ in range(ESSAIS_MAXIMUM):
        essais.verifier("visiteur")
        essais.noter("visiteur")
    with pytest.raises(Refus):
        essais.verifier("visiteur")


def test_inscription_avec_une_passkey_demesuree_refusee(chemin, connecte, monkeypatch):
    """Rien ne prouve qu'une passkey vient d'un vrai appareil : une clé énorme remplirait le disque."""
    with connecte(chemin) as site:
        comptes_avant = len(Base(chemin).utilisateurs())
        for grosse in ({"identifiant": b"x" * 1024}, {"modulo": 40_000}):
            appareil = Appareil()
            appareil.identifiant = grosse.get("identifiant", appareil.identifiant)
            if "modulo" in grosse:  # clé RSA factice : { type: RSA, algorithme: RS256, n, e }
                appareil.cose = cbor2.dumps({1: 3, 3: -257, -1: b"\xff" * grosse["modulo"], -2: b"\x01\x00\x01"})
            options = site.post("/api/inscription/options").json()
            reponse = site.post("/api/inscription", json=appareil.creer(options))
            assert reponse.status_code in {400, 413}, reponse.text
        assert len(Base(chemin).utilisateurs()) == comptes_avant


def test_nombre_de_passkeys_limite(chemin, connecte):
    with connecte(chemin) as site:
        assert site.put("/api/codes", json={"preuves": PREUVES}).status_code == 204
        for _ in range(PASSKEYS_MAXIMUM - 1):
            options = site.post("/api/passkeys/options").json()
            assert site.post("/api/passkeys", json=Appareil().creer(options)).status_code == 204
        # Refusé avant que l'appareil ne crée une passkey qui ne servirait à rien
        refus = site.post("/api/passkeys/options")
        assert refus.status_code == 409 and str(PASSKEYS_MAXIMUM) in refus.json()["detail"]
        # Un compte plein se récupère quand même : sans session, personne ne pourrait y faire de la place
        site.cookies.clear()
        options = site.post("/api/recuperation/options", json={"preuve": PREUVES[0]}).json()
        assert site.post("/api/recuperation", json=Appareil().creer(options)).status_code == 204
        assert len(site.get("/api/compte").json()["passkeys"]) == PASSKEYS_MAXIMUM + 1


def test_deux_ajouts_en_meme_temps_ne_depassent_pas_la_limite(chemin, connecte, monkeypatch):
    monkeypatch.setattr("retro.comptes.PASSKEYS_MAXIMUM", 2)
    with connecte(chemin) as site:
        demandes = []
        for _ in range(2):
            options = site.post("/api/passkeys/options").json()
            demandes.append((options, dict(site.cookies)))
        codes = []
        for options, cookies in demandes:
            site.cookies = cookies
            codes.append(site.post("/api/passkeys", json=Appareil().creer(options)).status_code)
        assert codes == [204, 409]


def test_changer_de_compte_oublie_le_mot_de_passe_en_attente(alice):
    connexions = alice.app.state.connexions
    (avant,) = connexions.tentatives
    alice.post("/api/connexion", json=alice.appareil.signer(alice.post("/api/connexion/options").json()))
    assert list(connexions.tentatives) == [avant]  # la même personne a seulement confirmé
    alice.inscrire()
    assert not connexions.tentatives


def test_essais_de_codes_comptes_par_compte(chemin, connecte):
    """Derrière une même adresse, les erreurs de l'un ne bloquent pas l'autre."""
    with connecte(chemin) as site:
        assert site.put("/api/codes", json={"preuves": PREUVES}).status_code == 204
        essayer = lambda: site.post("/api/cle/code", json={"preuve": AUTRES_PREUVES[0]}).status_code  # noqa: E731
        assert [essayer() for _ in range(ESSAIS_MAXIMUM + 1)] == [403] * ESSAIS_MAXIMUM + [429]
        site.cookies.clear()
        site.inscrire()
        assert essayer() == 403


def test_seuls_les_fichiers_du_site_sont_publics(tmp_path, connecte):
    (tmp_path / "site" / "assets").mkdir(parents=True)
    for nom in ("index.html", "autre.txt", "assets/page.js"):
        (tmp_path / "site" / nom).write_text("contenu")
    with connecte(tmp_path / "b.sqlite", site=tmp_path / "site") as site:
        site.cookies.clear()
        assert site.get("/assets/page.js").status_code == 200
        assert site.get("/autre.txt").status_code == site.get("/assets/%2e%2e/autre.txt").status_code == 401


def test_echanges_avec_renault_en_https():
    adresses = [valeur for pays in const.AVAILABLE_LOCALES.values() for nom, valeur in pays.items() if nom.endswith("url")]
    assert adresses and all(adresse.startswith("https://") for adresse in adresses)
