"""Déconnecter My Renault (EF-44) et supprimer son compte (EF-45), avec un faux Renault."""

import asyncio
import sqlite3
import time
from contextlib import closing

import pytest
from faux_renault import CODE, MOT_DE_PASSE, personne, voiture

from retro import collecteur
from retro.base import Base, Etat
from retro.coffre import Coffre
from retro.comptes import DUREE_CONFIRMATION
from retro.reglages import Reglages

VIN, AUTRE_VIN = "VF1ATEST000001234", "VF1BTEST000004321"
# Reconnaissables dans les fichiers : SQLite écrit un nombre à virgule en binaire, mais une date en texte
POSITION_LE = "2026-12-09T08:07:06Z"


@pytest.fixture
def reglages(tmp_path, monkeypatch):
    monkeypatch.setattr(collecteur, "DELAI_BASE", 0.02)
    monkeypatch.setattr(collecteur, "DECALAGE", 0)
    Base(tmp_path / "b.sqlite").fermer()
    Coffre(tmp_path / "b.sqlite", tmp_path / "cles").preparer()
    return Reglages(base=tmp_path / "b.sqlite", cles=tmp_path / "cles", intervalle=600)


@pytest.fixture
def site(reglages, connecte):
    with connecte(reglages.base) as navigateur:
        yield navigateur


def lire(reglages, requete, *valeurs):
    with closing(sqlite3.connect(reglages.base)) as cnx, cnx:
        return cnx.execute(requete, valeurs).fetchall()


def connecter(site, renault, identifiant="alice@exemple.fr", *voitures):
    renault.comptes[identifiant] = personne(*(voitures or [voiture(VIN)]))
    assert site.post("/api/renault/connexion", json={"identifiant": identifiant, "motDePasse": MOT_DE_PASSE}).status_code == 200


def rouler(reglages, utilisateur, vin):
    base = Base(reglages.base)
    numero = base.vehicule(utilisateur, vin, "Clio", None, None, "2026-12-09T08:10:00+00:00")
    base.enregistrer(numero, Etat(5689, 47.2, -1.5, POSITION_LE), "2026-12-09T08:10:00+00:00")
    base.fermer()
    return numero


def deconnecter(site, fermer=False):
    return site.post("/api/renault/deconnexion", json={"fermerSessions": fermer})


def supprimer(site, fermer=False):
    return site.post("/api/compte/suppression", json={"fermerSessions": fermer})


def collecter(reglages, *etapes):
    """Lance la collecte. Chaque étape est une action, ou une condition à attendre."""

    async def scenario():
        arret = asyncio.Event()
        collecte = asyncio.create_task(collecteur.tourner(reglages, arret))
        try:
            for etape in etapes:
                fin = time.monotonic() + 5
                while (await asyncio.to_thread(etape)) is False:
                    assert not collecte.done() and time.monotonic() < fin, "rien ne s'est passé"
                    await asyncio.sleep(0.02)
        finally:
            arret.set()
            await asyncio.wait_for(collecte, timeout=5)

    asyncio.run(scenario())


# Déconnecter My Renault


def test_deconnecter_garde_l_historique(site, renault, reglages):
    connecter(site, renault)
    numero = rouler(reglages, 1, VIN)
    Base(reglages.base).vehicule(1, AUTRE_VIN, "Twingo", None, None, "t0", suivi=None)
    reponse = deconnecter(site)
    assert reponse.status_code == 200 and reponse.json()["statut"] is None
    assert site.get("/api/session").json()["renault"] is None
    assert site.get(f"/api/vehicules/{numero}/etat").json()["kilometrage"] == 5689
    assert lire(reglages, "SELECT * FROM connexions_renault") == lire(reglages, "SELECT * FROM fermetures") == []
    assert lire(reglages, "SELECT vin FROM vehicules") == [(VIN,)]  # une voiture sans historique ne sert plus à rien


def test_deconnecter_ne_laisse_pas_de_trace_dans_les_fichiers(site, renault, reglages):
    connecter(site, renault)
    ouverte = Base(reglages.base)  # comme le collecteur, qui garde la base ouverte
    ouverte.vehicule(1, AUTRE_VIN, "Twingo", None, None, "t0", suivi=None)
    [(acces,)] = lire(reglages, "SELECT acces FROM connexions_renault")
    contenu = lambda: b"".join(f.read_bytes() for f in reglages.base.parent.glob("b.sqlite*"))  # noqa: E731
    assert acces in contenu() and AUTRE_VIN.encode() in contenu()
    deconnecter(site)
    assert acces not in contenu() and AUTRE_VIN.encode() not in contenu()
    ouverte.fermer()


def test_plus_aucun_appel_apres_une_deconnexion(site, renault, reglages):
    connecter(site, renault)
    connecter_bob(site, renault)
    appels = []
    collecter(
        reglages,
        lambda: lire(reglages, "SELECT COUNT(*) FROM connexions_renault WHERE listee_le IS NOT NULL") == [(2,)],
        lambda: lire(reglages, "UPDATE vehicules SET suivi = 1"),
        lambda: lire(reglages, "SELECT COUNT(*) FROM releves") == [(2,)],
        lambda: deconnecter(site),
        lambda: time.sleep(0.2),
        lambda: appels.append(renault.appels.copy()),
        # Un relevé serait dû tout de suite si la collecte de ce compte continuait
        lambda: lire(reglages, "UPDATE vehicules SET suivi = 1"),
        lambda: time.sleep(0.3),
        lambda: appels.append(renault.appels.copy()),
    )
    assert appels[0] == appels[1]
    assert lire(reglages, "SELECT utilisateur_id FROM connexions_renault") == [(2,)]


def connecter_bob(site, renault):
    alice = dict(site.cookies)
    site.cookies.clear()
    site.inscrire()
    connecter(site, renault, "bob@exemple.fr", voiture(AUTRE_VIN, "Zoé"))
    bob = dict(site.cookies)
    site.cookies.clear()
    site.cookies.update(alice)
    return bob


@pytest.mark.parametrize("partir", [deconnecter, supprimer])
def test_releve_en_cours_au_moment_de_partir_jamais_enregistre(site, renault, reglages, partir):
    connecter(site, renault)
    rouler(reglages, 1, VIN)
    collecter(
        reglages,
        lambda: setattr(renault, "lent", 0.3),
        lambda: renault.appels["location"] >= 1,  # Renault n'a pas encore répondu
        lambda: partir(site),
        lambda: time.sleep(0.5),
    )
    assert lire(reglages, "SELECT COUNT(*) FROM releves") == [(1 if partir is deconnecter else 0,)]


def test_voitures_jamais_ajoutees_apres_une_deconnexion_pendant_leur_recherche(site, renault, reglages):
    connecter(site, renault)
    collecter(
        reglages,
        lambda: setattr(renault, "lent", 0.3),
        lambda: renault.appels["vehicles"] >= 1,
        lambda: deconnecter(site),
        lambda: time.sleep(0.5),
    )
    assert lire(reglages, "SELECT * FROM vehicules") == []


def test_fermer_aussi_les_sessions_chez_renault(site, renault, reglages, caplog):
    caplog.set_level("INFO")
    connecter(site, renault)
    telephone = "jeton-secret-du-telephone"
    renault.jetons |= {telephone: "alice@exemple.fr", "jeton-secret-de-bob": "bob@exemple.fr"}
    collecter(reglages, lambda: deconnecter(site, fermer=True), lambda: telephone not in renault.jetons)
    assert list(renault.jetons.values()) == ["bob@exemple.fr"]
    assert lire(reglages, "SELECT * FROM fermetures") == []
    assert "secret" not in caplog.text


def test_fermeture_reessayee_puis_abandonnee(site, renault, reglages, monkeypatch, avancer):
    monkeypatch.setattr(collecteur, "PAUSE_FERMETURE", 0.05)
    connecter(site, renault)
    renault.refus["accounts.logout"] = 500001
    deconnecter(site, fermer=True)
    attente = lambda: lire(reglages, "SELECT COUNT(*) FROM fermetures")  # noqa: E731
    collecter(reglages, lambda: renault.appels["accounts.logout"] >= 2)
    assert attente() == [(1,)]
    avancer(collecteur.DUREE_FERMETURE + 1)  # l'accès n'est pas gardé pour toujours
    avant = renault.appels["accounts.logout"]
    collecter(reglages, lambda: attente() == [(0,)])
    assert renault.appels["accounts.logout"] == avant


def test_une_seule_demande_de_fermeture_entre_deux_pauses(site, renault, reglages):
    connecter(site, renault)
    renault.refus["accounts.logout"] = 500001
    deconnecter(site, fermer=True)
    collecter(reglages, lambda: renault.appels["accounts.logout"] >= 1, lambda: time.sleep(0.3))
    assert renault.appels["accounts.logout"] == 1


def test_fermeture_en_cours_reprise_apres_un_arret_de_retro(site, renault, reglages, caplog):
    connecter(site, renault)
    deconnecter(site, fermer=True)
    renault.lent = 0.3
    collecter(reglages, lambda: renault.appels["accounts.logout"] >= 1)  # arrêt avant la réponse
    assert lire(reglages, "SELECT COUNT(*) FROM fermetures") == [(1,)]
    assert not [r for r in caplog.records if r.levelname in ("WARNING", "ERROR")]
    renault.lent = 0
    collecter(reglages, lambda: lire(reglages, "SELECT COUNT(*) FROM fermetures") == [(0,)])


def test_session_deja_fermee_chez_renault(site, renault, reglages):
    connecter(site, renault)
    renault.refus["accounts.logout"] = 403005
    deconnecter(site, fermer=True)
    collecter(reglages, lambda: lire(reglages, "SELECT COUNT(*) FROM fermetures") == [(0,)])


def test_se_reconnecter_annule_la_fermeture_en_attente(site, renault, reglages):
    # Elle fermerait aussi la nouvelle session
    connecter(site, renault)
    deconnecter(site, fermer=True)
    assert lire(reglages, "SELECT COUNT(*) FROM fermetures") == [(1,)]
    connecter(site, renault)
    assert lire(reglages, "SELECT COUNT(*) FROM fermetures") == [(0,)]


def test_changer_de_cle_garde_les_fermetures_en_attente(site, renault, reglages):
    connecter(site, renault)
    deconnecter(site, fermer=True)
    assert reglages.coffre.changer_cle() == 0
    collecter(reglages, lambda: lire(reglages, "SELECT COUNT(*) FROM fermetures") == [(0,)])
    assert renault.jetons == {}


def test_cle_perdue_avant_la_fermeture(site, renault, reglages, caplog):
    connecter(site, renault)
    deconnecter(site, fermer=True)
    for fichier in reglages.cles.iterdir():
        fichier.unlink()
    collecter(reglages, lambda: lire(reglages, "SELECT COUNT(*) FROM fermetures") == [(0,)])
    assert "introuvable" in caplog.text and renault.appels["accounts.logout"] == 0


def test_deconnecter_oublie_une_connexion_en_cours(site, renault, reglages):
    connecter(site, renault)
    renault.comptes["alice@exemple.fr"] = personne(adresses=["a***@exemple.fr"])
    site.post("/api/renault/connexion", json={"identifiant": "alice@exemple.fr", "motDePasse": MOT_DE_PASSE})
    assert deconnecter(site).json()["adresses"] is None
    assert site.post("/api/renault/code", json={"code": CODE}).status_code == 409


# Supprimer son compte


def test_plus_aucune_ligne_ni_trace_dans_les_fichiers(site, renault, reglages):
    connecter(site, renault)
    rouler(reglages, 1, VIN)
    site.put("/api/codes", json={"preuves": [f"{i:043}" for i in range(10)]})
    identifiant = site.get("/api/compte").json()["identifiant"]
    bob = connecter_bob(site, renault)
    rouler(reglages, 2, AUTRE_VIN)
    ouverte = Base(reglages.base)  # comme le collecteur, qui garde la base ouverte
    ouverte.utilisateurs()
    contenu = lambda: b"".join(f.read_bytes() for f in reglages.base.parent.glob("b.sqlite*"))  # noqa: E731
    reperes = [VIN.encode(), identifiant.encode()]
    assert all(r in contenu() for r in reperes)

    assert supprimer(site).status_code == 204

    tables = {t for t, in lire(reglages, "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}
    assert tables == {
        "utilisateurs", "passkeys", "codes_recuperation", "sessions", "vehicules", "connexions_renault", "releves",
        "cle_publique", "fermetures",  # une nouvelle table doit être vidée elle aussi
    }
    assert lire(reglages, "SELECT id FROM utilisateurs") == [(2,)]
    for table in ("passkeys", "codes_recuperation", "sessions", "vehicules", "connexions_renault"):
        assert {u for u, in lire(reglages, f"SELECT utilisateur_id FROM {table}")} <= {2}
    assert lire(reglages, "SELECT vin FROM releves JOIN vehicules ON vehicules.id = vehicule_id") == [(AUTRE_VIN,)]
    assert lire(reglages, "SELECT COUNT(*) FROM releves") == [(1,)]
    assert lire(reglages, "SELECT * FROM fermetures") == [] == lire(reglages, "PRAGMA foreign_key_check")
    assert not any(r in contenu() for r in reperes)
    assert contenu().count(POSITION_LE.encode()) == 1  # celle de bob
    ouverte.fermer()

    assert site.get("/api/compte").status_code == 401
    site.cookies.clear()
    site.cookies.update(bob)
    assert [v["modele"] for v in site.get("/api/vehicules").json()] == ["Clio"]


def test_supprimer_ferme_aussi_les_sessions_chez_renault(site, renault, reglages):
    connecter(site, renault)
    collecter(reglages, lambda: supprimer(site, fermer=True), lambda: renault.jetons == {})
    assert lire(reglages, "SELECT * FROM fermetures") == lire(reglages, "SELECT * FROM utilisateurs") == []


def test_supprimer_oublie_le_mot_de_passe_en_attente(site, renault):
    renault.comptes["alice@exemple.fr"] = personne(adresses=["a***@exemple.fr"])
    site.post("/api/renault/connexion", json={"identifiant": "alice@exemple.fr", "motDePasse": MOT_DE_PASSE})
    assert len(site.app.state.connexions.tentatives) == 1
    supprimer(site)
    assert site.app.state.connexions.tentatives == {}


def test_supprimer_sans_connexion_my_renault(site, reglages):
    assert supprimer(site, fermer=True).status_code == 204
    assert lire(reglages, "SELECT * FROM utilisateurs") == lire(reglages, "SELECT * FROM fermetures") == []


def test_la_passkey_d_un_compte_supprime_n_ouvre_plus_rien(connecte, tmp_path):
    with connecte(tmp_path / "b.sqlite") as site:
        site.cookies.clear()
        appareil = site.inscrire()
        supprimer(site)
        options = site.post("/api/connexion/options").json()
        reponse = site.post("/api/connexion", json=appareil.signer(options))
        assert reponse.status_code == 403 and "aucun compte" in reponse.json()["detail"]


@pytest.mark.parametrize("partir", [deconnecter, supprimer])
def test_passkey_recente_exigee(site, renault, reglages, avancer, partir):
    connecter(site, renault)
    avancer(DUREE_CONFIRMATION + 1)
    assert partir(site).status_code == 403
    assert len(lire(reglages, "SELECT * FROM connexions_renault")) == len(lire(reglages, "SELECT * FROM utilisateurs")) == 1


@pytest.mark.parametrize("partir", [deconnecter, supprimer])
def test_demande_d_un_autre_site_refusee(site, reglages, partir):
    site.headers["Origin"] = "http://localhost:3000"
    assert partir(site).status_code == 403
    assert len(lire(reglages, "SELECT * FROM utilisateurs")) == 1
