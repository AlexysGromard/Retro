import re
import stat
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from appareil import Appareil, b64

from retro import comptes as module
from retro.base import Base
from retro.comptes import DUREE_INACTIVITE, DUREE_SESSION, PRECISION_UTILISATION, Comptes
from retro.defis import DUREE_DEFI, Refus

ORIGINE = "http://localhost:8000"


@pytest.fixture
def comptes(tmp_path):
    return Comptes(tmp_path / "b.sqlite", ORIGINE)


def inscrire(comptes, appareil=None):
    appareil = appareil or Appareil()
    jeton, options = comptes.commencer_inscription()
    return appareil, comptes.terminer_inscription(jeton, appareil.creer(options))


def lignes(comptes, table):
    with comptes.ouvrir() as cnx:
        return cnx.execute(f"SELECT * FROM {table}").fetchall()


def test_inscription_puis_connexion_sans_rien_saisir(comptes):
    appareil, session = inscrire(comptes)
    utilisateur = comptes.session(session).utilisateur
    comptes.fermer_session(session)
    assert comptes.session(session) is None
    jeton, options = comptes.commencer_connexion()
    assert not options["allowCredentials"]  # l'appareil propose lui-même la passkey
    nouvelle = comptes.terminer_connexion(jeton, appareil.signer(options))
    assert comptes.session(nouvelle).utilisateur == utilisateur and nouvelle != session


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


def test_plusieurs_comptes(comptes):
    premiere, seconde = inscrire(comptes)[1], inscrire(comptes)[1]
    assert comptes.session(premiere).utilisateur != comptes.session(seconde).utilisateur
    noms = {comptes.compte(comptes.session(s))["identifiant"] for s in (premiere, seconde)}
    assert len(noms) == 2


def test_session_fermee_apres_inactivite(comptes, avancer):
    _, session = inscrire(comptes)
    avancer(DUREE_INACTIVITE - 60)
    assert comptes.session(session)  # l'utilisation prolonge la session
    avancer(DUREE_INACTIVITE - 60)
    assert comptes.session(session)
    avancer(DUREE_INACTIVITE + 60)
    assert comptes.session(session) is None


def test_session_fermee_apres_sa_duree_maximale_meme_utilisee(comptes, avancer):
    _, session = inscrire(comptes)
    for _ in range(DUREE_SESSION // 86400 - 1):
        avancer(86400)
        assert comptes.session(session)
    avancer(86400)
    assert comptes.session(session) is None


def test_session_valable_meme_si_la_base_ne_peut_plus_etre_modifiee(comptes, avancer, caplog):
    # Disque plein : l'historique reste consultable, comme pendant une panne de Renault (ENF-11)
    _, session = inscrire(comptes)
    avancer(PRECISION_UTILISATION)
    with comptes.ouvrir() as cnx:
        cnx.execute("CREATE TRIGGER plein BEFORE UPDATE ON sessions BEGIN SELECT RAISE(ABORT, 'disque plein'); END")
    assert comptes.session(session) and "disque plein" in caplog.text


def test_base_reservee_a_son_proprietaire_et_sans_jeton_utilisable(comptes):
    jeton, _ = comptes.commencer_connexion()
    _, session = inscrire(comptes)
    assert stat.S_IMODE(comptes.chemin.stat().st_mode) == 0o600
    contenu = b"".join(f.read_bytes() for f in comptes.chemin.parent.glob("b.sqlite*"))
    assert session.encode() not in contenu and jeton.encode() not in contenu


def secourir(monkeypatch, chemin, *reponses):
    """Lance « python -m retro.comptes » en tapant ces réponses."""
    reponses = iter(reponses)
    monkeypatch.setenv("RETRO_BASE", str(chemin))
    monkeypatch.setattr("builtins.input", lambda _: next(reponses))
    return module.main()


def test_code_de_secours_quand_tout_est_perdu(comptes, monkeypatch, capsys):
    _, session = inscrire(comptes)
    utilisateur = comptes.session(session).utilisateur
    assert secourir(monkeypatch, comptes.chemin, "1") == 0
    sortie = capsys.readouterr().out
    (code,) = re.findall(r"(?:[0-9A-Z]{5}-){4}[0-9A-Z]{5}", sortie)
    preuve = module.prouver(code.replace("-", ""))
    jeton, options = comptes.commencer_recuperation(preuve, "ici")
    nouvelle = comptes.terminer_recuperation(jeton, Appareil().creer(options))
    assert comptes.session(nouvelle).utilisateur == utilisateur
    with pytest.raises(Refus, match="code"):
        comptes.commencer_recuperation(preuve, "ici")
    contenu = b"".join(f.read_bytes() for f in comptes.chemin.parent.glob("b.sqlite*"))
    assert code.encode() not in contenu and code.replace("-", "").encode() not in contenu and preuve not in contenu


def test_preuve_identique_a_celle_du_navigateur():
    # Même valeur dans site/src/donnees/codes.test.ts
    assert b64(module.prouver("0123456789ABCDEFGHJKMNPQR")) == "EZr95AYwxIwsXg52t53apdJR5upOV-Oz3Wv0gBD6V5c"


def test_code_de_secours_pour_le_compte_demande(comptes, monkeypatch, capsys):
    sessions = [inscrire(comptes)[1] for _ in range(2)]
    nom = comptes.compte(comptes.session(sessions[1]))["identifiant"]
    comptes.renommer_passkey(sessions[0], 1, "Clé\x1b[2J\n  2. retro-faux")
    comptes.renommer_passkey(sessions[1], 2, "Mon téléphone")
    base = Base(comptes.chemin)
    base.vehicule(2, "VIN1", "Clio", None, None, "2026-12-24")
    base.fermer()
    for reponse in ("", "0", "3", "-1", "retro"):
        with pytest.raises(SystemExit, match="Aucun compte choisi"):
            secourir(monkeypatch, comptes.chemin, reponse)
    assert lignes(comptes, "codes_recuperation") == []
    capsys.readouterr()
    assert secourir(monkeypatch, comptes.chemin, " 2 ") == 0
    liste, _, resultat = capsys.readouterr().out.partition("Code de récupération")
    # De quoi reconnaître son compte sans pouvoir ouvrir le site
    assert re.search(rf"2\. {nom}.*Mon téléphone.*Clio", liste) and nom in resultat
    # Le nom choisi par quelqu'un d'autre ne peut ni commander le terminal ni ajouter une ligne
    assert "\x1b" not in liste and len(liste.splitlines()) == 3
    assert [comptes.compte(comptes.session(s))["codesRestants"] for s in sessions] == [0, 1]


@pytest.mark.parametrize("existe", [True, False], ids=["base sans compte", "base absente"])
def test_code_de_secours_sans_compte(tmp_path, monkeypatch, existe):
    chemin = tmp_path / "b.sqlite"
    if existe:
        Comptes(chemin, ORIGINE)
    with pytest.raises(SystemExit, match="créez"):
        secourir(monkeypatch, chemin)
    assert chemin.exists() == existe  # une faute de frappe dans RETRO_BASE ne crée rien
