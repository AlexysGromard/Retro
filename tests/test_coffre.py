import fcntl
import json
import os
import stat
import threading
import traceback

import pytest

from retro import cle, coffre
from retro.coffre import Coffre, CoffreError

EXCLURE = coffre.exclure_des_sauvegardes  # remplacée dans les autres tests (conftest.py)
ACCES = {"locale": "fr_FR", "login_token": "jeton-secret", "compte": "retro-un"}


@pytest.fixture
def mon_coffre(tmp_path):
    return Coffre(tmp_path / "secrets" / "renault.json", tmp_path / "ailleurs" / "cles")


def en_clair(mon_coffre, texte=None):
    """Fichier d'accès tel que Rétro l'enregistrait avant de le chiffrer."""
    mon_coffre.chemin.parent.mkdir(mode=0o700, exist_ok=True)
    mon_coffre.chemin.write_text(json.dumps(ACCES) if texte is None else texte)
    mon_coffre.chemin.chmod(0o600)


def seule_cle(mon_coffre):
    (fichier,) = mon_coffre.cles.iterdir()
    return fichier


def test_acces_chiffre_et_reserve_au_proprietaire(mon_coffre):
    mon_coffre.ecrire(ACCES)
    assert mon_coffre.lire() == ACCES
    for fichier in (mon_coffre.chemin, seule_cle(mon_coffre)):
        assert stat.S_IMODE(fichier.stat().st_mode) == 0o600
        assert stat.S_IMODE(fichier.parent.stat().st_mode) == 0o700
        assert "jeton-secret" not in fichier.read_text() and "retro-un" not in fichier.read_text()


@pytest.mark.parametrize("reste", [False, True], ids=["neuf", "reste d'une coupure"])
def test_jamais_lisible_par_d_autres_meme_un_instant(tmp_path, monkeypatch, reste):
    droits, ecrire = [], os.fdopen

    def surveiller(fd, *args, **options):
        fichier = ecrire(fd, *args, **options)
        vrai = fichier.write
        fichier.write = lambda texte: (droits.append(stat.S_IMODE(os.fstat(fd).st_mode)), vrai(texte))
        return fichier

    if reste:
        (tmp_path / "x.tmp").touch(0o644)
    monkeypatch.setattr(coffre.os, "fdopen", surveiller)
    coffre.enregistrer(tmp_path / "x", "secret")
    assert droits == [0o600] and (tmp_path / "x").read_text() == "secret"


def test_fichier_lisible_par_d_autres_refuse(mon_coffre):
    mon_coffre.ecrire(ACCES)
    for fichier in (mon_coffre.chemin, seule_cle(mon_coffre)):
        fichier.chmod(0o644)
        with pytest.raises(CoffreError, match="chmod 600"):
            mon_coffre.lire()
        fichier.chmod(0o600)


def test_fichier_absent(mon_coffre):
    with pytest.raises(CoffreError, match="retro.connexion"):
        mon_coffre.lire()


def test_copie_illisible_sans_la_cle(mon_coffre, tmp_path):
    mon_coffre.ecrire(ACCES)
    voleur = Coffre(mon_coffre.chemin, tmp_path / "cles-du-voleur")
    with pytest.raises(CoffreError, match="introuvable"):
        voleur.lire()
    voleur.cles.mkdir()
    fausse = voleur.cles / seule_cle(mon_coffre).name
    fausse.touch(0o600)
    fausse.write_bytes(coffre.Fernet.generate_key())
    with pytest.raises(CoffreError, match="ne s'ouvre pas avec sa clé"):
        voleur.lire()


@pytest.mark.parametrize(
    "contenu",
    ["", '{"login_token": "jeton-sec', "[]", "{}", '{"chiffre": 3}', '{"cle": 3, "chiffre": "x"}', '{"cle": "../../x", "chiffre": "x"}'],
)
def test_fichier_abime(mon_coffre, contenu):
    en_clair(mon_coffre, contenu)
    with pytest.raises(CoffreError, match="retro.connexion") as erreur:
        mon_coffre.lire()
    assert "jeton-sec" not in "".join(traceback.format_exception(erreur.value))
    mon_coffre.ecrire(ACCES)
    assert mon_coffre.lire() == ACCES


def test_nom_de_cle_trafique_ne_supprime_rien_d_autre(mon_coffre, tmp_path):
    mon_coffre.preparer()
    precieux = tmp_path / "ailleurs" / "precieux"
    precieux.touch()
    en_clair(mon_coffre, '{"cle": "../precieux", "chiffre": "x"}')
    mon_coffre.ecrire(ACCES)
    assert precieux.exists()


@pytest.mark.parametrize("contenu", ["", "trop-court"])
def test_cle_abimee(mon_coffre, contenu):
    mon_coffre.ecrire(ACCES)
    seule_cle(mon_coffre).write_text(contenu)
    with pytest.raises(CoffreError, match="abîmée"):
        mon_coffre.lire()
    mon_coffre.ecrire(ACCES)  # une nouvelle connexion suffit
    assert mon_coffre.lire() == ACCES and seule_cle(mon_coffre)


def test_acces_en_clair_repris_puis_efface(mon_coffre, caplog):
    en_clair(mon_coffre)
    provisoire = mon_coffre.chemin.with_suffix(".tmp")  # reste d'un enregistrement interrompu
    provisoire.write_text(json.dumps(ACCES))
    assert mon_coffre.lire() == ACCES
    assert [f.name for f in mon_coffre.chemin.parent.iterdir()] == ["renault.json"]
    assert "jeton-secret" not in mon_coffre.chemin.read_text()
    # Ses anciennes copies restent lisibles : le dire, une fois
    assert mon_coffre.lire() == ACCES and caplog.text.count("Si un accès est volé") == 1


def test_acces_en_clair_refuse_s_il_ne_peut_pas_etre_chiffre(mon_coffre):
    en_clair(mon_coffre)
    mon_coffre.cles.parent.write_text("un fichier à la place du dossier")
    with pytest.raises(OSError):
        mon_coffre.lire()
    assert json.loads(mon_coffre.chemin.read_text()) == ACCES  # rien n'est perdu


def test_changement_de_cle(mon_coffre, tmp_path):
    mon_coffre.ecrire(ACCES)
    copie = Coffre(tmp_path / "copie.json", mon_coffre.cles)
    copie.chemin.touch(0o600)
    copie.chemin.write_text(mon_coffre.chemin.read_text())
    mon_coffre.changer_cle()
    assert mon_coffre.lire() == ACCES and seule_cle(mon_coffre)
    with pytest.raises(CoffreError, match="introuvable"):
        copie.lire()


def test_deux_copies_de_retro_ont_chacune_leur_cle(mon_coffre, tmp_path):
    # Le dossier des clés est commun à toute la session de l'ordinateur
    autre = Coffre(tmp_path / "autre" / "renault.json", mon_coffre.cles)
    mon_coffre.ecrire(ACCES)
    autre.ecrire(ACCES | {"compte": "retro-deux"})
    mon_coffre.changer_cle()
    assert autre.lire()["compte"] == "retro-deux" and mon_coffre.lire()["compte"] == "retro-un"


@pytest.mark.parametrize("ecriture", [1, 2])
def test_changement_de_cle_interrompu(mon_coffre, monkeypatch, ecriture):
    mon_coffre.ecrire(ACCES)
    vraie, appels = coffre.enregistrer, []

    def pleine(chemin, texte):
        appels.append(chemin)
        if len(appels) == ecriture:
            raise OSError("disque plein")
        vraie(chemin, texte)

    with monkeypatch.context() as m:
        m.setattr(coffre, "enregistrer", pleine)
        with pytest.raises(OSError):
            mon_coffre.changer_cle()
    assert mon_coffre.lire() == ACCES and seule_cle(mon_coffre)  # pas de clé en trop à chaque essai


def test_changement_de_cle_refuse_si_l_acces_est_illisible(mon_coffre):
    mon_coffre.ecrire(ACCES)
    fichier = seule_cle(mon_coffre)
    bonne = fichier.read_text()
    fichier.write_bytes(coffre.Fernet.generate_key())
    with pytest.raises(CoffreError):
        mon_coffre.changer_cle()
    fichier.write_text(bonne)
    assert mon_coffre.lire() == ACCES


def test_un_seul_processus_a_la_fois(mon_coffre):
    # Sans attendre, un changement de clé remettrait l'ancien jeton à la place de celui d'une connexion faite en même temps
    mon_coffre.ecrire(ACCES)
    dossier = os.open(mon_coffre.chemin.parent, os.O_RDONLY)
    fcntl.flock(dossier, fcntl.LOCK_EX)
    actions = [mon_coffre.lire, mon_coffre.changer_cle, lambda: mon_coffre.attribuer("x"), lambda: mon_coffre.ecrire(ACCES)]
    fils = [threading.Thread(target=action) for action in actions]
    for fil in fils:
        fil.start()
        fil.join(0.05)
    assert all(fil.is_alive() for fil in fils)
    os.close(dossier)
    for fil in fils:
        fil.join(5)
    assert mon_coffre.lire() == ACCES and seule_cle(mon_coffre)


def test_disque_plein_ne_laisse_aucun_reste(mon_coffre, monkeypatch):
    # La collecte réessaie toutes les 5 secondes : un reste à chaque essai remplirait le dossier
    mon_coffre.ecrire(ACCES)

    def plein(fd):
        raise OSError("disque plein")

    for _ in range(3):
        with monkeypatch.context() as m, pytest.raises(OSError):
            m.setattr(coffre.os, "fsync", plein)
            mon_coffre.changer_cle()
    assert mon_coffre.lire() == ACCES and seule_cle(mon_coffre)
    assert [f.name for f in mon_coffre.chemin.parent.iterdir()] == ["renault.json"]


def test_ancienne_cle_supprimee_meme_apres_une_coupure(mon_coffre, monkeypatch):
    # Sinon une ancienne copie de l'accès s'ouvrirait toujours
    mon_coffre.ecrire(ACCES)
    ancienne = seule_cle(mon_coffre)
    with monkeypatch.context() as m, pytest.raises(KeyboardInterrupt):

        def coupure(*_, **__):
            raise KeyboardInterrupt

        m.setattr(coffre.Path, "unlink", coupure)
        mon_coffre.changer_cle()
    assert ancienne.exists()
    assert mon_coffre.lire() == ACCES and seule_cle(mon_coffre) != ancienne


@pytest.mark.parametrize(("systeme", "appels"), [("darwin", 1), ("linux", 0)])
def test_cles_hors_des_sauvegardes_du_mac(mon_coffre, monkeypatch, systeme, appels):
    commandes = []
    monkeypatch.setattr(coffre, "exclure_des_sauvegardes", EXCLURE)
    monkeypatch.setattr(coffre.sys, "platform", systeme)
    monkeypatch.setattr(coffre.subprocess, "run", lambda commande, **_: commandes.append(commande))
    mon_coffre.ecrire(ACCES)
    mon_coffre.changer_cle()
    assert commandes == [["/usr/bin/tmutil", "addexclusion", str(mon_coffre.cles)]] * appels  # une fois


def test_sauvegardes_non_reglables_sans_empecher_la_connexion(mon_coffre, monkeypatch, caplog):
    def absent(*_, **__):
        raise FileNotFoundError("tmutil")

    monkeypatch.setattr(coffre, "exclure_des_sauvegardes", EXCLURE)
    monkeypatch.setattr(coffre.sys, "platform", "darwin")
    monkeypatch.setattr(coffre.subprocess, "run", absent)
    mon_coffre.ecrire(ACCES)
    assert mon_coffre.lire() == ACCES and str(mon_coffre.cles) in caplog.text


def test_acces_deja_attribue_jamais_donne_a_un_autre(mon_coffre):
    mon_coffre.ecrire(ACCES)
    mon_coffre.attribuer("retro-deux")
    assert mon_coffre.lire()["compte"] == "retro-un"


def test_commande_pour_changer_de_cle(mon_coffre, monkeypatch, capsys):
    monkeypatch.setenv("RETRO_COFFRE", str(mon_coffre.chemin))
    monkeypatch.setenv("RETRO_CLES", str(mon_coffre.cles))
    assert cle.main() == 1  # aucun accès enregistré ici
    mon_coffre.ecrire(ACCES)
    avant = seule_cle(mon_coffre).read_text()
    assert cle.main() == 0
    assert seule_cle(mon_coffre).read_text() != avant and mon_coffre.lire() == ACCES
    seule_cle(mon_coffre).unlink()
    assert cle.main() == 1
    sortie = capsys.readouterr().out
    assert "Aucun accès" in sortie and "introuvable" in sortie
    assert "jeton-secret" not in sortie and avant not in sortie
