"""Positions lisibles par leur seul propriétaire : ni avec la base, ni avec les clés du serveur (R-3, R-7)."""

import os
import sqlite3
import struct
import time
from base64 import urlsafe_b64decode
from contextlib import closing

import pytest
from appareil import Appareil, b64
from cryptography.exceptions import InvalidTag
from fastapi.testclient import TestClient
from proprietaire import Proprietaire

from retro import api, positions
from retro.base import Base, Etat
from retro.comptes import DUREE_CONFIRMATION, Comptes, prouver
from retro.defis import ESSAIS_MAXIMUM, Refus
from retro.positions import Protection

VIN = "VF1ATEST000001234"
LATITUDE, LONGITUDE = 47.21837, -1.55362
POSITION_LE = "2026-12-09T08:07:06Z"
ETAT = Etat(5689, LATITUDE, LONGITUDE, POSITION_LE, 176, 9)
QUAND = "2026-12-09T08:10:00+00:00"


@pytest.fixture
def chemin(tmp_path):
    return tmp_path / "b.sqlite"


@pytest.fixture
def base(chemin):
    base = Base(chemin)
    yield base
    base.fermer()


@pytest.fixture
def comptes(chemin):
    return Comptes(chemin, "http://localhost:8000")


def en_clair(dossier):
    """Vrai si une coordonnée se retrouve dans un des fichiers, écrite en binaire ou en texte."""
    contenu = b"".join(f.read_bytes() for f in dossier.rglob("*") if f.is_file())
    formes = [struct.pack(ordre, v) for v in (LATITUDE, LONGITUDE) for ordre in (">d", "<d")]
    return any(forme in contenu for forme in [*formes, b"47.218", b"1.5536"])


def decoder(texte):
    return urlsafe_b64decode(texte + "==")


def protection(proprietaire):
    return Protection(proprietaire.publique, os.urandom(positions.TAILLE_ENVELOPPE))


def inscrire(comptes, proprietaire=None):
    """Appareil, session et numéro du compte."""
    appareil = Appareil()
    jeton, options = comptes.commencer_inscription()
    session = comptes.terminer_inscription(jeton, appareil.creer(options), proprietaire and protection(proprietaire))
    return appareil, session, comptes.session(session).utilisateur


def recuperer(comptes, preuve, cle=None):
    appareil = Appareil()
    jeton, options = comptes.commencer_recuperation(preuve, "ici")
    return appareil, options["cle"], comptes.terminer_recuperation(jeton, appareil.creer(options), cle)


def dix():
    return [os.urandom(32) for _ in range(10)]


def enveloppes(nombre=10):
    return [os.urandom(positions.TAILLE_ENVELOPPE) for _ in range(nombre)]


def etat(comptes, session):
    return comptes.compte(comptes.session(session))


# Collecte


def test_ni_la_base_ni_les_cles_du_serveur_ne_donnent_une_position(tmp_path, chemin, base, comptes):
    moi = Proprietaire()
    _, _, numero = inscrire(comptes, moi)
    voiture = base.vehicule(numero, VIN, "Clio", None, None, QUAND)
    assert base.enregistrer(voiture, ETAT, QUAND)
    assert not en_clair(tmp_path)
    ((chiffree,),) = base.cnx.execute("SELECT position FROM releves").fetchall()
    assert moi.ouvrir(voiture, chiffree) == (LATITUDE, LONGITUDE)
    for autre, vehicule in ((Proprietaire(), voiture), (moi, voiture + 1)):
        with pytest.raises(InvalidTag):
            autre.ouvrir(vehicule, chiffree)


def test_sans_cle_le_kilometrage_est_garde_mais_pas_la_position(tmp_path, base, comptes):
    _, _, numero = inscrire(comptes)
    voiture = base.vehicule(numero, VIN, "Clio", None, None, QUAND)
    assert base.enregistrer(voiture, ETAT, QUAND)
    assert not base.enregistrer(voiture, ETAT, QUAND)
    assert base.cnx.execute("SELECT kilometrage, position, position_le FROM releves").fetchall() == [(5689, None, None)]
    assert not en_clair(tmp_path)


def test_meme_taille_pour_toutes_les_positions(base, comptes):
    # Une longueur variable donnerait un indice sur les coordonnées
    _, _, numero = inscrire(comptes, Proprietaire())
    voiture = base.vehicule(numero, VIN, "Clio", None, None, QUAND)
    for i, lieu in enumerate([(0.0, 0.0), (LATITUDE, LONGITUDE), (-89.123456789, 179.99999999)]):
        base.enregistrer(voiture, Etat(i, *lieu), QUAND)
    assert len(base.cnx.execute("SELECT DISTINCT length(position) FROM releves").fetchall()) == 1


def test_releve_identique_reconnu_sans_relire_la_position(chemin, base, comptes):
    _, _, numero = inscrire(comptes, Proprietaire())
    voiture = base.vehicule(numero, VIN, "Clio", None, None, QUAND)
    assert base.enregistrer(voiture, ETAT, "t1") and not base.enregistrer(voiture, ETAT, "t2")
    relancee = Base(chemin)
    assert not relancee.enregistrer(voiture, ETAT, "t3")  # la date GPS suffit
    # Sans date GPS, seul le collecteur qui a vu la position précédente peut comparer
    for quand, latitude, nouveau in (("t4", 47.2, True), ("t5", 47.2, False), ("t6", 47.3, True), ("t7", 47.3, False)):
        assert relancee.enregistrer(voiture, Etat(5689, latitude, LONGITUDE), quand) is nouveau
    # Même date, autre endroit : rien ne doit se perdre
    assert relancee.enregistrer(voiture, ETAT, "t8")
    assert relancee.enregistrer(voiture, Etat(5689, 48.0, LONGITUDE, POSITION_LE, 176, 9), "t9")
    # Sans date GPS, une voiture déplacée pendant un arrêt de Rétro ne se reconnaît pas : dans le doute, on enregistre
    relancee.enregistrer(voiture, Etat(5689, 48.0, LONGITUDE), "ta")
    relancee.fermer()
    encore = Base(chemin)
    assert encore.enregistrer(voiture, Etat(5689, 48.5, LONGITUDE), "tb")
    encore.fermer()


def test_deplacement_garde_apres_une_panne_de_la_base(chemin, base, comptes):
    _, _, numero = inscrire(comptes, Proprietaire())
    voiture = base.vehicule(numero, VIN, "Clio", None, None, QUAND)
    base.enregistrer(voiture, Etat(1, 47.2, LONGITUDE), "t1")
    base.cnx.execute("PRAGMA busy_timeout = 0")
    with closing(sqlite3.connect(chemin, isolation_level=None)) as autre:
        autre.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError):
            base.enregistrer(voiture, Etat(1, 47.3, LONGITUDE), "t2")
        autre.execute("ROLLBACK")
    assert base.enregistrer(voiture, Etat(1, 47.3, LONGITUDE), "t3")


# Clé


def test_cle_creee_a_la_connexion_puis_jamais_remplacee(comptes):
    moi = Proprietaire()
    appareil, session, _ = inscrire(comptes)
    assert etat(comptes, session)["positions"] == "sans_cle"
    comptes.proteger(session, appareil.identifiant, protection(moi))
    assert etat(comptes, session)["positions"] == "protegees"
    with pytest.raises(Refus, match="autre clé"):
        comptes.proteger(session, appareil.identifiant, protection(Proprietaire()))
    neuve = protection(moi)  # la réponse précédente s'est perdue
    comptes.proteger(session, appareil.identifiant, neuve)
    # Aucune enveloppe n'est écrasée : la passkey donne peut-être un autre secret sur un autre appareil
    recue = decoder(comptes.cle(comptes.session(session))["enveloppe"])
    assert len(recue) == 2 * positions.TAILLE_ENVELOPPE and recue.endswith(neuve.enveloppe)
    for _ in range(9):
        comptes.proteger(session, appareil.identifiant, derniere := protection(moi))
    finale = decoder(comptes.cle(comptes.session(session))["enveloppe"])
    assert len(finale) == positions.ENVELOPPES_MAXIMUM * positions.TAILLE_ENVELOPPE
    assert finale[: positions.TAILLE_ENVELOPPE] == recue[: positions.TAILLE_ENVELOPPE] and finale.endswith(derniere.enveloppe)


def test_cle_refusee_si_la_session_est_celle_d_une_autre_passkey(comptes):
    # Deux onglets, deux comptes, un seul cookie : la clé de l'un n'est jamais donnée à l'autre
    appareil, _, _ = inscrire(comptes)
    _, autre_session, _ = inscrire(comptes)
    with pytest.raises(Refus, match="autre onglet"):
        comptes.proteger(autre_session, appareil.identifiant, protection(Proprietaire()))
    assert etat(comptes, autre_session)["positions"] == "sans_cle"


def test_cle_et_codes_demandent_une_passkey_verifiee_il_y_a_peu(comptes, avancer):
    appareil, session, _ = inscrire(comptes)
    avancer(DUREE_CONFIRMATION)
    with pytest.raises(Refus, match="Confirmez"):
        comptes.proteger(session, appareil.identifiant, protection(Proprietaire()))


@pytest.mark.parametrize("cle", ["compte", "autre", None], ids=["même clé", "autre clé", "sans PRF"])
def test_passkey_ajoutee(comptes, cle):
    moi, seconde = Proprietaire(), Appareil()
    _, session, _ = inscrire(comptes, moi)
    envoyee = {"compte": protection(moi), "autre": protection(Proprietaire()), None: None}[cle]
    jeton, options = comptes.commencer_ajout(session)
    comptes.terminer_ajout(session, jeton, seconde.creer(options), envoyee)
    # Jamais refusée : l'appareil a déjà enregistré la passkey
    assert [p["ouvrePositions"] for p in etat(comptes, session)["passkeys"]] == [True, cle == "compte"]
    jeton, options = comptes.commencer_connexion()
    session = comptes.terminer_connexion(jeton, seconde.signer(options))
    recue = comptes.cle(comptes.session(session))
    assert recue == {"publique": b64(moi.publique), "enveloppe": b64(envoyee.enveloppe) if cle == "compte" else None}
    assert etat(comptes, session)["positions"] == ("protegees" if cle == "compte" else "autre_passkey")


def test_ajouter_une_passkey_ne_cree_pas_la_cle(comptes):
    _, session, _ = inscrire(comptes)
    jeton, options = comptes.commencer_ajout(session)
    comptes.terminer_ajout(session, jeton, Appareil().creer(options), protection(Proprietaire()))
    assert etat(comptes, session)["positions"] == "sans_cle"


# Codes de récupération


def test_un_code_donne_son_enveloppe_et_la_nouvelle_passkey_recoit_la_sienne(comptes):
    moi, preuves, gardees = Proprietaire(), dix(), enveloppes()
    _, session, _ = inscrire(comptes, moi)
    comptes.remplacer_codes(session, preuves, moi.publique, gardees)
    assert etat(comptes, session)["codesOuvrentPositions"]
    neuve = protection(moi)
    _, cle, session = recuperer(comptes, preuves[3], neuve)
    assert cle == {"publique": b64(moi.publique), "enveloppe": b64(gardees[3])}
    assert comptes.cle(comptes.session(session))["enveloppe"] == b64(neuve.enveloppe)
    # Rien ne prouve que la nouvelle passkey redonnera son secret : le code utilisé ouvre encore les positions...
    assert comptes.ouvrir_avec_code(comptes.session(session), preuves[3], "ici")["enveloppe"] == b64(gardees[3])
    comptes.remplacer_codes(session, dix(), moi.publique, enveloppes())  # ... jusqu'aux prochains codes
    with pytest.raises(Refus, match="inconnu"):
        comptes.ouvrir_avec_code(comptes.session(session), preuves[3], "ici")


def test_code_utilise_garde_son_enveloppe_tant_que_la_nouvelle_passkey_n_ouvre_rien(comptes):
    # La page a pu être fermée entre la création de la passkey et sa confirmation
    moi, preuves, gardees = Proprietaire(), dix(), enveloppes()
    _, session, _ = inscrire(comptes, moi)
    comptes.remplacer_codes(session, preuves, moi.publique, gardees)
    _, _, session = recuperer(comptes, preuves[0])
    assert etat(comptes, session)["positions"] == "autre_passkey"
    with pytest.raises(Refus, match="déjà servi"):  # il ne rouvre plus le compte
        comptes.commencer_recuperation(preuves[0], "ici")
    assert comptes.ouvrir_avec_code(comptes.session(session), preuves[0], "ici")["enveloppe"] == b64(gardees[0])
    # Recréer des codes maintenant n'efface pas ce qui ouvre encore les positions
    nouvelles = dix()
    comptes.remplacer_codes(session, nouvelles)
    comptes.remplacer_codes(session, nouvelles := dix())
    assert etat(comptes, session)["codesRestants"] == 10 and not etat(comptes, session)["codesOuvrentPositions"]
    for i in (0, 7):
        assert comptes.ouvrir_avec_code(comptes.session(session), preuves[i], "ici")["enveloppe"] == b64(gardees[i])
        with pytest.raises(Refus, match="déjà servi"):
            comptes.commencer_recuperation(preuves[i], "ici")


def test_code_d_un_autre_compte_ou_sans_enveloppe_refuse(comptes):
    moi, preuves = Proprietaire(), dix()
    appareil, session, _ = inscrire(comptes)
    comptes.remplacer_codes(session, preuves)  # avant la clé : comme tous les codes des versions précédentes
    comptes.garder_codes(session, preuves[0])
    comptes.proteger(session, appareil.identifiant, protection(moi))
    assert not etat(comptes, session)["codesOuvrentPositions"]
    with pytest.raises(Refus, match="pas vos positions"):
        comptes.ouvrir_avec_code(comptes.session(session), preuves[0], "ici")
    _, autre, _ = inscrire(comptes, Proprietaire())
    with pytest.raises(Refus, match="inconnu"):
        comptes.ouvrir_avec_code(comptes.session(autre), preuves[0], "ici")
    for _ in range(ESSAIS_MAXIMUM - 1):
        with pytest.raises(Refus, match="inconnu"):
            comptes.ouvrir_avec_code(comptes.session(autre), os.urandom(32), "ici")
    with pytest.raises(Refus, match="Trop d'essais"):
        comptes.ouvrir_avec_code(comptes.session(autre), os.urandom(32), "ici")


def test_codes_refuses_s_ils_n_ouvrent_pas_la_cle_du_compte(comptes):
    moi, preuves = Proprietaire(), dix()
    _, session, _ = inscrire(comptes, moi)
    comptes.remplacer_codes(session, preuves, moi.publique, enveloppes())
    for publique, gardees in ((Proprietaire().publique, enveloppes()), (moi.publique, None), (None, enveloppes())):
        with pytest.raises(Refus, match="positions"):
            comptes.remplacer_codes(session, dix(), publique, gardees)
    assert comptes.commencer_recuperation(preuves[0], "ici")  # les précédents marchent toujours
    _, sans_cle, _ = inscrire(comptes)
    with pytest.raises(Refus, match="positions"):
        comptes.remplacer_codes(sans_cle, dix(), moi.publique, enveloppes())


def test_code_de_secours_rouvre_le_compte_sans_les_positions(comptes):
    moi, anciennes = Proprietaire(), dix()
    _, session, numero = inscrire(comptes, moi)
    comptes.remplacer_codes(session, anciennes, moi.publique, enveloppes())
    code = comptes.creer_code_de_secours(numero).replace("-", "")
    _, cle, session = recuperer(comptes, prouver(code))
    assert cle["enveloppe"] is None and etat(comptes, session)["positions"] == "autre_passkey"
    # Plus rien n'ouvre les positions : il peut au moins recréer des codes pour son compte
    preuves = dix()
    comptes.remplacer_codes(session, preuves)
    assert etat(comptes, session)["codesRestants"] == 10 and not etat(comptes, session)["codesOuvrentPositions"]
    recuperer(comptes, preuves[0])
    with pytest.raises(Refus, match="déjà servi"):  # la feuille perdue ne rouvre plus le compte
        comptes.commencer_recuperation(anciennes[0], "ici")


# Reprise des positions d'une version précédente

ANCIENNE_BASE = """
CREATE TABLE vehicules (id INTEGER PRIMARY KEY, vin TEXT NOT NULL UNIQUE, modele TEXT, code_modele TEXT, energie TEXT, ajoute_le TEXT NOT NULL);
CREATE TABLE releves (id INTEGER PRIMARY KEY, vehicule_id INTEGER NOT NULL REFERENCES vehicules (id), horodatage TEXT NOT NULL,
    verifie_le TEXT NOT NULL, kilometrage REAL, latitude REAL, longitude REAL, position_le TEXT, autonomie REAL, carburant REAL);
INSERT INTO vehicules VALUES (3, 'VF1ATEST000001234', 'Clio', NULL, NULL, '2026-12-01');
"""


@pytest.fixture
def ancienne(chemin):
    with closing(sqlite3.connect(chemin)) as cnx:
        cnx.execute("PRAGMA secure_delete = OFF")  # activé d'office sur certains systèmes
        cnx.executescript(ANCIENNE_BASE)
        with cnx:
            cnx.executemany(
                "INSERT INTO releves VALUES (?, 3, ?, ?, ?, ?, ?, NULL, 400, 30)",
                [(i, f"t{i:03}", f"t{i:03}", i, LATITUDE, LONGITUDE + i) for i in range(1, 300)],
            )
            cnx.execute("INSERT INTO releves VALUES (300, 3, 't300', 't300', 300, NULL, NULL, NULL, 400, 30)")
            # Supprimées par une version qui ne les effaçait pas du fichier
            cnx.execute("DELETE FROM releves WHERE id BETWEEN 100 AND 200")
    return chemin


def test_anciennes_positions_chiffrees_puis_effacees_des_fichiers(tmp_path, ancienne):
    collecteur = Base(ancienne)  # tourne pendant la reprise
    comptes, moi = Comptes(ancienne, "http://localhost:8000"), Proprietaire()
    assert en_clair(tmp_path)  # le test sait les trouver
    appareil, session, numero = inscrire(comptes)
    comptes.proteger(session, appareil.identifiant, protection(moi))
    assert not en_clair(tmp_path)
    lignes = collecteur.cnx.execute("SELECT id, position FROM releves WHERE position IS NOT NULL").fetchall()
    assert {i: moi.ouvrir(3, position) for i, position in lignes} == {
        i: (LATITUDE, LONGITUDE + i) for i in range(1, 300) if not 100 <= i <= 200
    }
    assert collecteur.cnx.execute("SELECT kilometrage, position FROM releves WHERE id = 300").fetchone() == (300, None)
    assert "latitude" not in {ligne[1] for ligne in collecteur.cnx.execute("PRAGMA table_info(releves)")}
    collecteur.fermer()


def test_voitures_sans_proprietaire_reprises_des_l_inscription(tmp_path, ancienne):
    comptes = Comptes(ancienne, "http://localhost:8000")
    inscrire(comptes, Proprietaire())
    assert not en_clair(tmp_path)


def test_anciennes_positions_d_un_autre_compte_laissees_a_son_proprietaire(ancienne):
    comptes, moi, autre = Comptes(ancienne, "http://localhost:8000"), Proprietaire(), Proprietaire()
    appareil, session, _ = inscrire(comptes)  # reprend la voiture
    inscrire(comptes, autre)
    with comptes.ouvrir() as cnx:
        assert cnx.execute("SELECT COUNT(*) FROM positions_en_clair").fetchone() == (198,)
    comptes.proteger(session, appareil.identifiant, protection(moi))
    with comptes.ouvrir() as cnx:
        assert cnx.execute("SELECT COUNT(*) FROM positions_en_clair").fetchone() == (0,)
        assert moi.ouvrir(3, cnx.execute("SELECT position FROM releves WHERE id = 1").fetchone()[0]) == (LATITUDE, LONGITUDE + 1)


@pytest.fixture
def ouverte(ancienne):
    """Base gardée ouverte par le collecteur : selon le système, SQLite efface sinon lui-même ses restes en la fermant."""
    collecteur = Base(ancienne)
    collecteur.cnx.execute("SELECT * FROM vehicules").fetchall()  # SQLite n'ouvre le fichier qu'à la première lecture
    yield ancienne
    collecteur.fermer()


def test_effacement_repris_au_lancement_suivant(tmp_path, ouverte, monkeypatch):
    comptes = Comptes(ouverte, "http://localhost:8000")
    with monkeypatch.context() as coupure:
        coupure.setattr(Comptes, "vider_journal", lambda self, **_: False)
        inscrire(comptes, Proprietaire())
    assert en_clair(tmp_path)
    Comptes(ouverte, "http://localhost:8000")
    assert not en_clair(tmp_path)


def test_cle_creee_pendant_l_effacement_d_un_autre_compte(ancienne, monkeypatch):
    comptes = Comptes(ancienne, "http://localhost:8000")
    appareil, session, _ = inscrire(comptes)
    with comptes.ouvrir() as cnx:  # la voiture d'un second compte, relevée par une ancienne version
        cnx.execute("INSERT INTO utilisateurs (identifiant, identifiant_passkey, cree_le) VALUES ('b', x'00', 't')")
        cnx.execute("INSERT INTO vehicules (id, utilisateur_id, vin, ajoute_le) VALUES (4, 2, 'VF1B', 't')")
        cnx.execute("INSERT INTO releves (id, vehicule_id, horodatage, verifie_le) VALUES (900, 4, 't', 't')")
        cnx.execute("INSERT INTO positions_en_clair VALUES (900, 1, 2)")
        cnx.commit()
    vider, passages = Comptes.vider_journal, []

    def vider_puis_autre(self, **options):
        fait = vider(self, **options)
        passages.append(1)
        if len(passages) == 1:
            with self.modifier() as cnx:
                self._creer_cle(cnx, 2, Proprietaire().publique)
        return fait

    monkeypatch.setattr(Comptes, "vider_journal", vider_puis_autre)
    comptes.proteger(session, appareil.identifiant, protection(Proprietaire()))
    assert len(passages) == 2 and comptes._marque() == 0


def test_effacement_reessaye_pendant_que_le_site_tourne(tmp_path, ouverte, monkeypatch):
    monkeypatch.setattr(api, "DELAI_EFFACEMENT", 0.05)
    with monkeypatch.context() as coupure:
        coupure.setattr(Comptes, "effacer_le_clair", lambda self: None)
        application = api.creer_api(ouverte)
        inscrire(Comptes(ouverte, "http://localhost:8000"), Proprietaire())
    assert en_clair(tmp_path)
    effacer, pannes = Comptes.effacer_le_clair, [RuntimeError("imprévue")]
    monkeypatch.setattr(Comptes, "effacer_le_clair", lambda self: effacer(self) if not pannes else (_ for _ in ()).throw(pannes.pop()))
    with TestClient(application, base_url="http://localhost:8000"):
        fin = time.monotonic() + 5
        while en_clair(tmp_path) and time.monotonic() < fin:
            time.sleep(0.05)
    assert not en_clair(tmp_path)


def test_rien_a_compacter_sans_ancienne_position(chemin, monkeypatch):
    comptes = Comptes(chemin, "http://localhost:8000")
    monkeypatch.setattr(Comptes, "vider_journal", lambda _, compacter=False: compacter and pytest.fail("compactée pour rien"))
    inscrire(comptes, Proprietaire())
    Comptes(chemin, "http://localhost:8000")


# Par le site


def test_de_l_inscription_a_la_lecture(base, connecte, tmp_path):
    site = connecte(tmp_path / "b.sqlite")
    assert site.get("/api/session").json()["positions"] == "protegees"
    voiture = base.vehicule(1, VIN, "Clio", None, None, QUAND)
    base.enregistrer(voiture, ETAT, QUAND)
    position = site.get(f"/api/vehicules/{voiture}/etat").json()["position"]
    assert site.proprietaire.ouvrir(voiture, position["chiffree"]) == (LATITUDE, LONGITUDE)
    assert position == {"chiffree": position["chiffree"], "transmiseLe": POSITION_LE}
    (releve,) = site.get(f"/api/vehicules/{voiture}/releves", params={"depuis": "2026-12-01T00:00:00Z"}).json()
    assert releve["position"] == position


def test_adresses_de_la_cle(connecte, tmp_path):
    moi, appareil = Proprietaire(), Appareil()
    site = connecte(tmp_path / "b.sqlite", appareil=appareil, proprietaire=None)
    envoi = {"passkey": b64(appareil.identifiant), **moi.protection()}
    assert site.get("/api/cle").json() == {"publique": None, "enveloppe": None}
    assert site.put("/api/cle", json=envoi).status_code == 204
    assert site.get("/api/cle").json() == {"publique": envoi["publique"], "enveloppe": envoi["enveloppe"]}
    preuves, gardees = [b64(p) for p in dix()], [b64(e) for e in enveloppes()]
    codes = {"preuves": preuves, "publique": envoi["publique"], "enveloppes": gardees}
    assert site.put("/api/codes", json=codes | {"enveloppes": gardees[:9]}).status_code == 422
    assert site.put("/api/codes", json=codes).status_code == 204
    assert site.put("/api/codes", json=codes | {"publique": None}).status_code == 409
    assert site.post("/api/cle/code", json={"preuve": preuves[1]}).json()["enveloppe"] == gardees[1]
    assert site.post("/api/recuperation/options", json={"preuve": preuves[2]}).json()["cle"]["enveloppe"] == gardees[2]


@pytest.mark.parametrize(
    "defaut", [{"publique": b64(b"\x04" + bytes(64))}, {"publique": b64(bytes(33))}, {"enveloppe": b64(bytes(124))}, {"enveloppe": "!" * 167}],
    ids=["hors de la courbe", "trop courte", "enveloppe courte", "illisible"],
)
def test_cle_malformee_refusee(connecte, tmp_path, defaut):
    appareil = Appareil()
    site = connecte(tmp_path / "b.sqlite", appareil=appareil, proprietaire=None)
    envoi = {"passkey": b64(appareil.identifiant), **Proprietaire().protection()} | defaut
    assert site.put("/api/cle", json=envoi).status_code == 422
    assert site.get("/api/cle").json()["publique"] is None


def test_cle_interdite_sans_session(connecte, tmp_path):
    site = connecte(tmp_path / "b.sqlite")
    site.cookies.clear()
    for methode, adresse in (("GET", "/api/cle"), ("PUT", "/api/cle"), ("POST", "/api/cle/code")):
        assert site.request(methode, adresse, json={}).status_code == 401


def test_rappel_tant_que_les_codes_n_ouvrent_pas_les_positions(connecte, tmp_path):
    appareil = Appareil()
    site = connecte(tmp_path / "b.sqlite", appareil=appareil, proprietaire=None)
    preuves = [b64(p) for p in dix()]
    site.put("/api/codes", json={"preuves": preuves})
    site.post("/api/codes/gardes", json={"preuve": preuves[0]})
    assert not site.get("/api/session").json()["sansCodes"]
    site.put("/api/cle", json={"passkey": b64(appareil.identifiant), **Proprietaire().protection()})
    assert site.get("/api/session").json()["sansCodes"]
