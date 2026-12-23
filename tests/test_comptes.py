import stat
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from appareil import Appareil

from retro import comptes as module
from retro.base import Base
from retro.comptes import DUREE_DEFI, DUREE_INACTIVITE, DUREE_SESSION, PRECISION_UTILISATION, Comptes, Refus

ORIGINE = "http://localhost:8000"


@pytest.fixture
def comptes(tmp_path):
    return Comptes(tmp_path / "b.sqlite", ORIGINE)


@pytest.fixture
def avancer(monkeypatch):
    """Avance l'horloge des comptes de quelques secondes."""
    vrai, decalage = module.time.time, [0]
    monkeypatch.setattr(module.time, "time", lambda: vrai() + decalage[0])

    def avancer(secondes):
        decalage[0] += secondes

    return avancer


def inscrire(comptes, appareil=None):
    appareil = appareil or Appareil()
    jeton, options = comptes.commencer_inscription()
    return appareil, comptes.terminer_inscription(jeton, appareil.creer(options))


def lignes(comptes, table):
    with comptes.ouvrir() as cnx:
        return cnx.execute(f"SELECT * FROM {table}").fetchall()


def test_inscription_puis_connexion_sans_rien_saisir(comptes):
    appareil, session = inscrire(comptes)
    utilisateur = comptes.utilisateur(session)
    assert utilisateur is not None
    comptes.fermer_session(session)
    assert comptes.utilisateur(session) is None
    jeton, options = comptes.commencer_connexion()
    assert not options["allowCredentials"]  # l'appareil propose lui-même la passkey
    nouvelle = comptes.terminer_connexion(jeton, appareil.signer(options))
    assert comptes.utilisateur(nouvelle) == utilisateur and nouvelle != session


def test_options_exigent_le_deverrouillage_et_preparent_le_chiffrement(comptes):
    options = comptes.commencer_inscription()[1]
    choix = options["authenticatorSelection"]
    assert (choix["residentKey"], choix["userVerification"]) == ("required", "required")
    assert options["extensions"] == {"prf": {}}
    assert options["rp"] == {"id": "localhost", "name": "Rétro"}
    assert comptes.commencer_connexion()[1]["userVerification"] == "required"


def test_defi_refuse_apres_usage(comptes):
    appareil, _ = inscrire(comptes)
    jeton, options = comptes.commencer_connexion()
    reponse = appareil.signer(options)
    comptes.terminer_connexion(jeton, reponse)
    with pytest.raises(Refus, match="expiré"):
        comptes.terminer_connexion(jeton, reponse)


def test_defi_refuse_apres_un_echec(comptes):
    appareil, _ = inscrire(comptes)
    jeton, options = comptes.commencer_connexion()
    with pytest.raises(Exception, match="signature"):
        comptes.terminer_connexion(jeton, appareil.signer(options) | {"response": appareil.signer(options)["response"] | {"signature": "AAAA"}})
    with pytest.raises(Refus, match="expiré"):
        comptes.terminer_connexion(jeton, appareil.signer(options))


def test_defi_refuse_apres_expiration(comptes, avancer):
    appareil, _ = inscrire(comptes)
    jeton, options = comptes.commencer_connexion()
    avancer(DUREE_DEFI + 1)
    with pytest.raises(Refus, match="expiré"):
        comptes.terminer_connexion(jeton, appareil.signer(options))


def test_defi_lie_au_navigateur_et_a_son_usage(comptes):
    appareil, _ = inscrire(comptes)
    jeton, options = comptes.commencer_connexion()
    autre, _ = comptes.commencer_connexion()
    with pytest.raises(Exception, match="challenge"):
        comptes.terminer_connexion(autre, appareil.signer(options))
    with pytest.raises(Refus):
        comptes.terminer_inscription(jeton, appareil.signer(options))
    with pytest.raises(Refus):
        comptes.terminer_connexion(None, appareil.signer(options))


def test_autre_domaine_refuse(comptes):
    faux_site = Appareil("https://retro.exemple")
    jeton, options = comptes.commencer_inscription()
    with pytest.raises(Exception, match="origin"):
        comptes.terminer_inscription(jeton, faux_site.creer(options))
    jeton, options = comptes.commencer_inscription()
    with pytest.raises(Exception, match="RP ID"):
        comptes.terminer_inscription(jeton, Appareil().creer(options | {"rp": {"id": "retro.exemple"}}))
    assert lignes(comptes, "utilisateurs") == []


def test_deverrouillage_exige_par_le_serveur(comptes):
    jeton, options = comptes.commencer_inscription()
    with pytest.raises(Exception, match="verif"):
        comptes.terminer_inscription(jeton, Appareil().creer(options, verifie=False))
    appareil, _ = inscrire(comptes)
    jeton, options = comptes.commencer_connexion()
    with pytest.raises(Exception, match="verif"):
        comptes.terminer_connexion(jeton, appareil.signer(options, verifie=False))


def test_passkey_inconnue_ou_d_un_autre_compte_refusee(comptes):
    appareil, _ = inscrire(comptes)
    inconnu = Appareil()
    inconnu.compte = appareil.compte
    jeton, options = comptes.commencer_connexion()
    with pytest.raises(Refus, match="aucun compte"):
        comptes.terminer_connexion(jeton, inconnu.signer(options))
    appareil.compte = b"un autre compte"
    jeton, options = comptes.commencer_connexion()
    with pytest.raises(ValueError, match="compte"):
        comptes.terminer_connexion(jeton, appareil.signer(options))


def test_passkey_copiee_detectee_par_son_compteur(comptes):
    appareil, _ = inscrire(comptes)
    appareil.compteur = 5
    jeton, options = comptes.commencer_connexion()
    comptes.terminer_connexion(jeton, appareil.signer(options))
    jeton, options = comptes.commencer_connexion()
    with pytest.raises(Exception, match="count"):
        comptes.terminer_connexion(jeton, appareil.signer(options))


def test_passkey_copiee_detectee_meme_en_meme_temps(comptes, monkeypatch):
    appareil, _ = inscrire(comptes)
    appareil.compteur = 5
    demandes = [(jeton, appareil.signer(options)) for jeton, options in (comptes.commencer_connexion() for _ in range(2))]
    verifier = module.webauthn.verify_authentication_response

    def lentement(**options):
        verifiee = verifier(**options)
        time.sleep(0.2)
        return verifiee

    monkeypatch.setattr(module.webauthn, "verify_authentication_response", lentement)
    with ThreadPoolExecutor() as fils:
        erreurs = [f.exception() for f in [fils.submit(comptes.terminer_connexion, *d) for d in demandes]]
    assert sorted(e is None for e in erreurs) == [False, True]


def test_un_seul_compte_meme_si_deux_inscriptions_sont_en_cours(comptes):
    assert comptes.inscription_ouverte()
    premiere, seconde = comptes.commencer_inscription(), comptes.commencer_inscription()
    comptes.terminer_inscription(premiere[0], Appareil().creer(premiere[1]))
    with pytest.raises(Refus, match="existe déjà"):
        comptes.terminer_inscription(seconde[0], Appareil().creer(seconde[1]))
    with pytest.raises(Refus, match="existe déjà"):
        comptes.commencer_inscription()
    assert len(lignes(comptes, "utilisateurs")) == 1 and not comptes.inscription_ouverte()


def test_session_fermee_apres_inactivite(comptes, avancer):
    _, session = inscrire(comptes)
    avancer(DUREE_INACTIVITE - 60)
    assert comptes.utilisateur(session)  # l'utilisation prolonge la session
    avancer(DUREE_INACTIVITE - 60)
    assert comptes.utilisateur(session)
    avancer(DUREE_INACTIVITE + 60)
    assert comptes.utilisateur(session) is None


def test_session_fermee_apres_sa_duree_maximale_meme_utilisee(comptes, avancer):
    _, session = inscrire(comptes)
    for _ in range(DUREE_SESSION // 86400 - 1):
        avancer(86400)
        assert comptes.utilisateur(session)
    avancer(86400)
    assert comptes.utilisateur(session) is None


def test_session_valable_meme_si_la_base_ne_peut_plus_etre_modifiee(comptes, avancer, caplog):
    # Disque plein : l'historique reste consultable, comme pendant une panne de Renault (ENF-11)
    _, session = inscrire(comptes)
    avancer(PRECISION_UTILISATION)
    with comptes.ouvrir() as cnx:
        cnx.execute("CREATE TRIGGER plein BEFORE UPDATE ON sessions BEGIN SELECT RAISE(ABORT, 'disque plein'); END")
    assert comptes.utilisateur(session) and "disque plein" in caplog.text


def test_base_reservee_a_son_proprietaire_et_sans_jeton_utilisable(comptes):
    jeton, _ = comptes.commencer_connexion()
    _, session = inscrire(comptes)
    assert stat.S_IMODE(comptes.chemin.stat().st_mode) == 0o600
    contenu = b"".join(f.read_bytes() for f in comptes.chemin.parent.glob("b.sqlite*"))
    assert session.encode() not in contenu and jeton.encode() not in contenu


def test_supprimer_le_compte_ferme_tout_et_garde_les_releves(comptes, monkeypatch, capsys):
    base = Base(comptes.chemin)
    base.vehicule("VIN1", "Clio", None, None, "2026-12-01T00:00:00+00:00")
    appareil, session = inscrire(comptes)
    en_cours, options = comptes.commencer_connexion()
    monkeypatch.setenv("RETRO_BASE", str(comptes.chemin))
    monkeypatch.setattr("builtins.input", lambda _: "non")
    assert module.main() == 1 and comptes.utilisateur(session)
    monkeypatch.setattr("builtins.input", lambda _: "oui")
    assert module.main() == 0 and "Rétro" in capsys.readouterr().out
    # Le compte suivant n'hérite de rien : ni session, ni connexion en cours, ni passkey
    _, nouvelle = inscrire(comptes)
    assert comptes.utilisateur(session) is None and comptes.utilisateur(nouvelle)
    with pytest.raises(Refus, match="expiré"):
        comptes.terminer_connexion(en_cours, appareil.signer(options))
    jeton, options = comptes.commencer_connexion()
    with pytest.raises(Refus, match="aucun compte"):
        comptes.terminer_connexion(jeton, appareil.signer(options))
    assert base.cnx.execute("SELECT vin FROM vehicules").fetchall() == [("VIN1",)]
    base.fermer()


def test_numero_de_compte_jamais_reutilise(comptes):
    # Sinon, une ligne oubliée d'un ancien compte appartiendrait au suivant
    premier = comptes.utilisateur(inscrire(comptes)[1])
    comptes.tout_supprimer()
    assert comptes.utilisateur(inscrire(comptes)[1]) != premier


def test_supprimer_sans_base_ne_cree_rien(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("RETRO_BASE", str(tmp_path / "absente.sqlite"))
    assert module.main() == 1 and "absente.sqlite" in capsys.readouterr().out
    assert not list(tmp_path.iterdir())
