"""Connexion à My Renault depuis le site, avec la vraie bibliothèque et un faux Renault."""

import hashlib
import sqlite3
import threading
import time
from contextlib import closing

import pytest
from faux_renault import CODE, MOT_DE_PASSE, personne, voiture

from retro import connexion as module
from retro.base import Base
from retro.coffre import Coffre
from retro.comptes import DUREE_CONFIRMATION

ADRESSE = "a***@exemple.fr"
SECRETS = ("secret", "secrete", MOT_DE_PASSE, CODE)


@pytest.fixture
def coffre(tmp_path):
    Base(tmp_path / "b.sqlite").fermer()
    coffre = Coffre(tmp_path / "b.sqlite", tmp_path / "cles")
    coffre.preparer()
    return coffre


@pytest.fixture
def site(coffre, connecte):
    with connecte(coffre.base) as navigateur:
        yield navigateur


def connecter(site, identifiant="alice@exemple.fr", mot_de_passe=MOT_DE_PASSE):
    return site.post("/api/renault/connexion", json={"identifiant": identifiant, "motDePasse": mot_de_passe})


def donner(site, code=CODE):
    return site.post("/api/renault/code", json={"code": code})


def acces(coffre):
    """Accès enregistrés, ouverts avec la clé du collecteur, par identifiant de compte Rétro."""
    base = Base(coffre.base)
    ouverts = {compte: coffre.ouvrir(compte, cle, chiffre) for _, _, compte, cle, chiffre in base.connexions()}
    base.fermer()
    return ouverts


def compte(site):
    return site.get("/api/compte").json()["identifiant"]


def autre_compte(site):
    site.cookies.clear()
    site.inscrire()


def test_connexion_sans_code(site, renault, coffre):
    renault.comptes["alice@exemple.fr"] = personne(voiture("VF1A"))
    assert site.get("/api/session").json()["renault"] is None
    reponse = connecter(site)
    assert reponse.status_code == 200
    assert reponse.json() == {
        "compte": compte(site), "confirme": True, "pret": True, "statut": "active", "listee": False, "adresses": None,
        "adresse": None, "vehicules": [],
    }
    personne_ = hashlib.sha256(b"alice@exemple.fr").hexdigest()
    assert acces(coffre) == {compte(site): {"locale": "fr_FR", "login_token": "jeton-secret-0", "personne": personne_}}
    assert site.get("/api/session").json()["renault"] == "active"


def test_connexion_avec_code(site, renault, coffre):
    renault.comptes["alice@exemple.fr"] = personne(adresses=[ADRESSE])
    etat = connecter(site).json()
    assert (etat["statut"], etat["adresses"], etat["adresse"]) == (None, [ADRESSE], 0)
    assert renault.envois == [ADRESSE] and acces(coffre) == {}
    # L'onglet d'un téléphone est rechargé pendant qu'on lit l'e-mail
    assert site.get("/api/renault").json() == etat
    faux = donner(site, "000000")
    assert faux.status_code == 422 and "incorrect" in faux.json()["detail"]
    assert donner(site).json()["statut"] == "active"
    assert list(acces(coffre)) == [compte(site)]


def test_plusieurs_adresses_et_nouvel_envoi(site, renault, coffre):
    renault.comptes["alice@exemple.fr"] = personne(adresses=[ADRESSE, "b***@exemple.fr"])
    assert connecter(site).json()["adresse"] is None and renault.envois == []
    assert donner(site).status_code == 409
    assert site.post("/api/renault/adresse", json={"numero": 2}).status_code == 404
    for _ in range(module.ENVOIS_MAXIMUM):
        assert site.post("/api/renault/adresse", json={"numero": 1}).json()["adresse"] == 1
    assert site.post("/api/renault/adresse", json={"numero": 1}).status_code == 429
    assert renault.envois == ["b***@exemple.fr"] * module.ENVOIS_MAXIMUM
    assert donner(site).json()["statut"] == "active"


@pytest.mark.parametrize(
    ("preparer", "message"),
    [
        (lambda r: r.comptes.clear(), "ne reconnaît pas"),
        (lambda r: setattr(r.comptes["alice@exemple.fr"], "erreur", 403100), "attend quelque chose"),
        (lambda r: setattr(r.comptes["alice@exemple.fr"], "erreur", 401020), "attend quelque chose"),
        (lambda r: setattr(r.comptes["alice@exemple.fr"], "erreur", 500001), "Recommencez"),
        (lambda r: setattr(r.comptes["alice@exemple.fr"], "erreur", 403120), "bloque"),
        (lambda r: r.comptes.update({"alice@exemple.fr": personne(code_requis=True)}), "aucune adresse"),
        (lambda r: setattr(r, "lent", 1), "ne répond pas"),
    ],
    ids=["mot de passe", "à valider", "captcha", "panne", "blocage", "sans adresse", "lenteur"],
)
def test_echec_explique_sans_rien_garder(site, renault, coffre, monkeypatch, caplog, preparer, message):
    caplog.set_level("DEBUG")
    monkeypatch.setattr(module, "DELAI_RENAULT", 0.3)
    renault.comptes["alice@exemple.fr"] = personne(voiture("VF1A"))
    preparer(renault)
    reponse = connecter(site)
    assert reponse.status_code >= 400 and message in reponse.json()["detail"]
    assert acces(coffre) == {} and site.get("/api/renault").json()["adresses"] is None
    journal = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("retro"))
    assert not any(secret in journal + reponse.text for secret in SECRETS)


APPELS_DU_CODE = ["accounts.tfa.email.completeVerification", "accounts.tfa.finalizeTFA", "accounts.login"]


@pytest.mark.parametrize("appel", APPELS_DU_CODE)
def test_echec_apres_le_code_demande_de_recommencer(site, renault, coffre, caplog, appel):
    # La bibliothèque a déjà oublié le mot de passe : redemander le code ne mènerait nulle part
    renault.comptes["alice@exemple.fr"] = personne(adresses=[ADRESSE])
    connecter(site)
    renault.refus[appel] = 500001
    reponse = donner(site)
    assert "Recommencez" in reponse.json()["detail"] and site.get("/api/renault").json()["adresses"] is None
    renault.refus.clear()
    connecter(site)
    assert donner(site).json()["statut"] == "active"


def test_code_demande_deux_fois_de_suite(site, renault):
    renault.comptes["alice@exemple.fr"] = personne(adresses=[ADRESSE])
    connecter(site)
    renault.valides = type("Jamais", (set,), {"__contains__": lambda self, x: False})()
    assert "Recommencez" in donner(site).json()["detail"]


def test_erreur_avec_l_adresse_complete_jamais_journalisee(site, renault, monkeypatch, caplog):
    # Une erreur HTTP cite l'adresse demandée, qui contient ici le code et les jetons de l'étape
    renault.comptes["alice@exemple.fr"] = personne(adresses=[ADRESSE])
    connecter(site)

    async def illisible(self, code):
        raise ValueError(f"https://exemple.fr/?code={code}&phvToken=phv-secret-1")

    monkeypatch.setattr(module.RenaultSession, "complete_two_factor_auth", illisible)
    reponse = donner(site)
    assert reponse.status_code == 502 and "ValueError" in caplog.text
    assert not any(secret in caplog.text + reponse.text for secret in SECRETS)


def test_trop_de_codes_faux(site, renault):
    renault.comptes["alice@exemple.fr"] = personne(adresses=[ADRESSE])
    connecter(site)
    reponses = [donner(site, "000000").json()["detail"] for _ in range(module.CODES_FAUX_MAXIMUM)]
    assert "Recommencez" in reponses[-1] and "Recommencez" not in reponses[-2]
    assert donner(site).status_code == 409


def test_mot_de_passe_oublie_apres_le_delai_ou_un_abandon(site, renault, monkeypatch):
    renault.comptes["alice@exemple.fr"] = personne(adresses=[ADRESSE])
    connexions = site.app.state.connexions
    connecter(site)
    assert len(connexions.tentatives) == 1
    assert site.delete("/api/renault/connexion").json()["adresses"] is None
    assert connexions.tentatives == {}
    monkeypatch.setattr(module, "DUREE_TENTATIVE", 0.2)
    connecter(site)
    time.sleep(0.5)  # sans aucune nouvelle demande du site
    assert connexions.tentatives == {}
    assert donner(site).status_code == 409


def test_recommencer_repart_pour_dix_minutes(site, renault, monkeypatch):
    renault.comptes["alice@exemple.fr"] = personne(adresses=[ADRESSE])
    monkeypatch.setattr(module, "DUREE_TENTATIVE", 0.4)
    connecter(site)
    time.sleep(0.25)
    monkeypatch.setattr(module, "DUREE_TENTATIVE", 60)
    connecter(site)
    time.sleep(0.4)  # la première tentative aurait expiré
    assert donner(site).json()["statut"] == "active"


@pytest.mark.parametrize("adresses", [[], [ADRESSE]], ids=["sans code", "avec code"])
@pytest.mark.parametrize("comment", ["annuler", "se déconnecter", "session fermée ailleurs"])
def test_abandon_pendant_que_renault_repond(site, renault, coffre, adresses, comment):
    renault.comptes["alice@exemple.fr"] = personne(adresses=adresses)
    renault.lent = 0.2
    reponses = []
    demande = threading.Thread(target=lambda: reponses.append(connecter(site)))
    demande.start()
    time.sleep(0.1)
    if comment == "session fermée ailleurs":
        with closing(sqlite3.connect(coffre.base)) as cnx, cnx:
            cnx.execute("DELETE FROM sessions")
    else:
        site.delete("/api/renault/connexion" if comment == "annuler" else "/api/session")
    demande.join()
    assert reponses[0].status_code in (401, 409)
    assert acces(coffre) == {} and site.app.state.connexions.tentatives == {}
    if comment == "annuler":  # l'abandon ne concerne que cette demande
        assert connecter(site).status_code == 200


def test_abandon_trop_tard(site, renault, coffre, monkeypatch):
    # L'accès est déjà enregistré : répondre « annulée » serait faux
    renault.comptes["alice@exemple.fr"] = personne()
    connexions = site.app.state.connexions
    ecrire = connexions._ecrire

    def ecrire_puis_abandonner(*arguments):
        ecrire(*arguments)
        connexions.abandons.update(connexions.occupes)

    monkeypatch.setattr(connexions, "_ecrire", ecrire_puis_abandonner)
    assert connecter(site).json()["statut"] == "active" and len(acces(coffre)) == 1


def test_mot_de_passe_oublie_meme_si_la_base_est_en_panne(site, renault, monkeypatch):
    renault.comptes["alice@exemple.fr"] = personne(adresses=[ADRESSE])
    connecter(site)

    def panne(jeton):
        raise sqlite3.OperationalError("disque plein")

    monkeypatch.setattr(site.app.state.connexions.comptes, "fermer_session", panne)
    assert site.delete("/api/session").status_code == 500
    assert site.app.state.connexions.tentatives == {}


def test_se_deconnecter_de_retro_abandonne_la_connexion(site, renault):
    renault.comptes["alice@exemple.fr"] = personne(adresses=[ADRESSE])
    appareil_perdu = dict(site.cookies)
    connecter(site)
    site.delete("/api/session")
    assert site.app.state.connexions.tentatives == {}  # le mot de passe est oublié tout de suite
    site.cookies = appareil_perdu
    assert donner(site).status_code == 401


# Limites


def test_connexions_limitees_par_compte_retro(site, renault, avancer):
    for i in range(module.CONNEXIONS_PAR_COMPTE):
        assert "ne reconnaît pas" in connecter(site, f"essai{i}@exemple.fr").json()["detail"]
    assert connecter(site, "alice@exemple.fr").status_code == 429
    assert renault.appels["accounts.login"] == module.CONNEXIONS_PAR_COMPTE
    avancer(3601)
    site.inscrire()  # la passkey doit être récente
    assert connecter(site, "alice@exemple.fr").status_code == 403
    assert renault.appels["accounts.login"] == module.CONNEXIONS_PAR_COMPTE + 1


def test_connexions_limitees_par_compte_my_renault(site, renault):
    # Plusieurs comptes Rétro ne permettent pas d'essayer plus de mots de passe sur la même personne
    for _ in range(module.CONNEXIONS_PAR_COMPTE):
        connecter(site, "victime@exemple.fr", "au hasard")
        autre_compte(site)
    assert connecter(site, " Victime@Exemple.fr ", "au hasard").status_code == 429
    assert renault.appels["accounts.login"] == module.CONNEXIONS_PAR_COMPTE


@pytest.mark.parametrize("identifiant", ["alice@exemple.fr\u200b", "alíce@exemple.fr", "alice @exemple.fr"])
def test_identifiant_deguise_refuse(site, renault, identifiant):
    # Renault y verrait peut-être le même compte, et la limite serait contournée
    assert connecter(site, identifiant).status_code == 422 and renault.appels == {}


def test_connexions_limitees_en_tout(site, renault):
    # Renault peut bloquer l'adresse de Rétro, donc tout le monde
    for i in range(module.CONNEXIONS_EN_TOUT):
        connecter(site, f"essai{i}@exemple.fr")
        if i % 4 == 3:
            autre_compte(site)
    assert connecter(site, "alice@exemple.fr").status_code == 429
    assert renault.appels["accounts.login"] == module.CONNEXIONS_EN_TOUT


def test_blocage_d_une_personne_puis_de_l_adresse_de_retro(site, renault, avancer):
    for nom in ("un", "deux"):
        renault.comptes[nom] = personne(erreur=403120)
    renault.comptes["alice@exemple.fr"] = personne()
    connecter(site, "un")
    assert connecter(site, "un").status_code == 429 and renault.appels["accounts.login"] == 1  # Renault n'est plus sollicité
    assert connecter(site).status_code == 200  # les autres ne sont pas gênés
    connecter(site, "deux")
    assert connecter(site).status_code == 429 and renault.appels["accounts.login"] == 3
    avancer(module.DUREE_BLOCAGE + 1)
    site.inscrire()
    assert connecter(site).status_code == 200


def test_double_clic(site, renault):
    renault.comptes["alice@exemple.fr"] = personne(adresses=[ADRESSE])
    renault.lent = 0.2
    codes = []
    clics = [threading.Thread(target=lambda: codes.append(connecter(site).status_code)) for _ in range(2)]
    for clic in clics:
        clic.start()
    for clic in clics:
        clic.join()
    assert sorted(codes) == [200, 409] and renault.envois == [ADRESSE]


# Qui peut connecter, et pour qui


def test_passkey_recente_exigee(site, renault, avancer):
    renault.comptes["alice@exemple.fr"] = personne()
    avancer(DUREE_CONFIRMATION + 1)
    assert site.get("/api/renault").json()["confirme"] is False
    assert connecter(site).status_code == 403 and renault.appels["accounts.login"] == 0


def test_session_retro_fermee_pendant_que_renault_repond(site, renault, coffre):
    renault.comptes["alice@exemple.fr"] = personne()
    renault.lent = 0.4
    reponses = []
    demande = threading.Thread(target=lambda: reponses.append(connecter(site)))
    demande.start()
    time.sleep(0.2)
    with closing(sqlite3.connect(coffre.base)) as cnx, cnx:
        cnx.execute("DELETE FROM sessions")
    demande.join()
    assert reponses[0].status_code == 401 and acces(coffre) == {}


def test_chacun_sa_connexion(site, renault, coffre):
    renault.comptes["alice@exemple.fr"] = personne(adresses=[ADRESSE])
    renault.comptes["bob@exemple.fr"] = personne()
    alice = compte(site)
    connecter(site)
    cookies = dict(site.cookies)
    autre_compte(site)
    assert site.get("/api/renault").json()["adresses"] is None and donner(site).status_code == 409
    connecter(site, "bob@exemple.fr")
    bob = compte(site)
    site.cookies.clear()
    site.cookies.update(cookies)
    donner(site)
    ouverts = acces(coffre)
    assert {c: renault.jetons[a["login_token"]] for c, a in ouverts.items()} == {alice: "alice@exemple.fr", bob: "bob@exemple.fr"}


def test_se_reconnecter_remplace_l_acces_et_garde_le_choix(site, renault, coffre):
    renault.comptes["alice@exemple.fr"] = personne()
    connecter(site)
    base = Base(coffre.base)
    (numero, utilisateur, *_), = base.connexions()
    clio = base.vehicule(utilisateur, "VF1A", "Clio", None, None, "t0")
    base.noter_connexion(numero, "a_reconnecter", fermee=True)
    assert site.get("/api/session").json()["renault"] == "a_reconnecter" and base.connexions() == []
    etat = connecter(site).json()
    assert etat["statut"] == "active" and [(v["id"], v["suivi"]) for v in etat["vehicules"]] == [(clio, True)]
    (nouveau, *_), = base.connexions()
    assert nouveau > numero
    base.noter_connexion(numero, "a_reconnecter", fermee=True)  # l'ancienne collecte n'agit pas sur la nouvelle connexion
    assert len(base.connexions()) == 1
    base.fermer()


def test_choisir_ses_voitures_et_pas_celles_d_un_autre(site, coffre):
    base = Base(coffre.base)
    alice = base.utilisateurs()[compte(site)]
    clio, twingo = (base.vehicule(alice, vin, vin, None, None, "t0", suivi=False) for vin in ("VF1A", "VF1B"))
    assert site.get("/api/vehicules").json() == []  # pas encore choisies
    autre_compte(site)
    bob = base.utilisateurs()[compte(site)]
    zoe = base.vehicule(bob, "VF1C", "Zoé", None, None, "t0")
    assert [v["id"] for v in site.get("/api/renault").json()["vehicules"]] == [zoe]
    assert site.put("/api/renault/suivis", json={"compte": compte(site), "vehicules": [clio]}).status_code == 204
    assert {vin: v[1] for vin, v in (base.vehicules(alice) | base.vehicules(bob)).items()} == {"VF1A": False, "VF1B": False, "VF1C": False}
    site.put("/api/renault/suivis", json={"compte": compte(site), "vehicules": [zoe]})
    assert [v["id"] for v in site.get("/api/vehicules").json()] == [zoe]
    base.fermer()


def test_changer_les_voitures_suivies_demande_la_passkey(site, coffre, avancer):
    """Un cookie volé ne doit pas suffire à arrêter les relevés."""
    base = Base(coffre.base)
    clio = base.vehicule(base.utilisateurs()[compte(site)], "VF1A", "Clio", None, None, "t0")
    avancer(DUREE_CONFIRMATION + 1)
    refus = site.put("/api/renault/suivis", json={"compte": compte(site), "vehicules": []})
    assert refus.status_code == 403 and "passkey" in refus.json()["detail"]
    # La passkey redemandée a pu ouvrir un autre compte que celui affiché
    autre_compte(site)
    refus = site.put("/api/renault/suivis", json={"compte": "retro-affiche", "vehicules": []})
    assert refus.status_code == 409 and "autre compte" in refus.json()["detail"]
    assert base.cnx.execute("SELECT id, suivi FROM vehicules").fetchall()[0][:] == (clio, 1)
    base.fermer()


def test_tout_decocher_n_est_pas_oublie(site, coffre):
    base = Base(coffre.base)
    utilisateur = base.utilisateurs()[compte(site)]
    clio, partie = (base.vehicule(utilisateur, vin, vin, None, None, "t0", suivi=None) for vin in ("VF1A", "VF1B"))
    lire = lambda: [(v["id"], v["suivi"]) for v in site.get("/api/renault").json()["vehicules"]]  # noqa: E731
    assert lire() == [(clio, None), (partie, None)]
    base.noter_presence(utilisateur, {"VF1A"})
    assert lire() == [(clio, None)]
    with base.cnx:  # choisie, puis partie avant son premier relevé : elle ne reste pas sur l'accueil
        base.cnx.execute("UPDATE vehicules SET suivi = 1 WHERE id = ?", (partie,))
    assert site.get("/api/vehicules").json() == []
    site.put("/api/renault/suivis", json={"compte": compte(site), "vehicules": []})
    assert lire() == [(clio, False)] and base.vehicules(utilisateur)["VF1B"][1] is True
    base.fermer()


def test_rien_n_est_demande_a_renault_si_l_acces_ne_peut_pas_etre_chiffre(tmp_path, connecte, renault):
    with connecte(tmp_path / "b.sqlite") as site:
        assert site.get("/api/renault").json()["pret"] is False
        assert connecter(site).status_code == 503
    assert renault.appels == {}


@pytest.mark.parametrize("corps", [{"motDePasse": MOT_DE_PASSE}, {"identifiant": "a", "motDePasse": [MOT_DE_PASSE]}, MOT_DE_PASSE])
def test_mot_de_passe_jamais_renvoye_par_une_demande_incorrecte(site, corps):
    reponse = site.post("/api/renault/connexion", json=corps)
    assert reponse.status_code == 422 and MOT_DE_PASSE not in reponse.text


def test_rien_en_clair_sur_le_disque(site, renault, coffre):
    renault.comptes["alice@exemple.fr"] = personne(adresses=[ADRESSE])
    connecter(site)
    donner(site)
    contenu = b"".join(f.read_bytes() for f in coffre.base.parent.rglob("*") if f.is_file())
    for secret in ("jeton-secret", "appareil-secret", MOT_DE_PASSE, "alice@exemple.fr"):
        assert secret.encode() not in contenu
