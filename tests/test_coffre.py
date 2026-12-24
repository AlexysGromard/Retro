import json
import stat
import traceback

import pytest

from retro import cle, coffre
from retro.coffre import Coffre, CoffreError

ACCES = {"locale": "fr_FR", "login_token": "jeton-secret", "compte": "retro-un"}


@pytest.fixture
def mon_coffre(tmp_path):
    return Coffre(tmp_path / "secrets" / "renault.json", tmp_path / "ailleurs" / "cle")


def en_clair(mon_coffre, texte=None):
    """Fichier d'accès tel que Rétro l'enregistrait avant de le chiffrer."""
    mon_coffre.chemin.parent.mkdir(mode=0o700)
    mon_coffre.chemin.write_text(json.dumps(ACCES) if texte is None else texte)
    mon_coffre.chemin.chmod(0o600)


def test_acces_chiffre_et_reserve_au_proprietaire(mon_coffre):
    mon_coffre.ecrire(ACCES)
    assert mon_coffre.lire() == ACCES
    for fichier in (mon_coffre.chemin, mon_coffre.cle):
        assert stat.S_IMODE(fichier.stat().st_mode) == 0o600
        assert stat.S_IMODE(fichier.parent.stat().st_mode) == 0o700
        assert "jeton-secret" not in fichier.read_text() and "retro-un" not in fichier.read_text()


def test_cle_jamais_lisible_par_d_autres_meme_un_instant(mon_coffre, monkeypatch):
    monkeypatch.setattr(coffre.os, "chmod", lambda *_: None)
    mon_coffre.ecrire(ACCES)
    assert stat.S_IMODE(mon_coffre.cle.stat().st_mode) == 0o600


@pytest.mark.parametrize("nom", ["chemin", "cle"])
def test_fichier_lisible_par_d_autres_refuse(mon_coffre, nom):
    mon_coffre.ecrire(ACCES)
    getattr(mon_coffre, nom).chmod(0o644)
    with pytest.raises(CoffreError, match="chmod 600"):
        mon_coffre.lire()


def test_fichier_absent(mon_coffre):
    with pytest.raises(CoffreError, match="retro.connexion"):
        mon_coffre.lire()


def test_copie_illisible_sans_la_cle(mon_coffre, tmp_path):
    mon_coffre.ecrire(ACCES)
    voleur = Coffre(mon_coffre.chemin, tmp_path / "autre")
    with pytest.raises(CoffreError, match="introuvable"):
        voleur.lire()
    assert not voleur.cle.exists()  # une clé neuve ferait croire que l'accès est abîmé
    Coffre(tmp_path / "x.json", voleur.cle).ecrire({})
    with pytest.raises(CoffreError, match="ne s'ouvre pas avec la clé"):
        voleur.lire()


@pytest.mark.parametrize("contenu", ["", '{"login_token": "jeton-sec', "[]", '{"chiffre": 3}'])
def test_fichier_abime(mon_coffre, contenu):
    en_clair(mon_coffre, contenu)
    mon_coffre.preparer()
    with pytest.raises(CoffreError, match="retro.connexion") as erreur:
        mon_coffre.lire()
    assert "jeton-sec" not in "".join(traceback.format_exception(erreur.value))


@pytest.mark.parametrize("contenu", ["", "\n", "trop-court"])
def test_cle_abimee_jamais_remplacee_d_office(mon_coffre, contenu):
    mon_coffre.ecrire(ACCES)
    mon_coffre.cle.write_text(contenu)
    for action in (mon_coffre.lire, mon_coffre.preparer, lambda: mon_coffre.ecrire(ACCES)):
        with pytest.raises(CoffreError, match="abîmée"):
            action()
    assert mon_coffre.cle.read_text() == contenu


def test_acces_en_clair_repris_puis_efface(mon_coffre):
    en_clair(mon_coffre)
    provisoire = mon_coffre.chemin.with_suffix(".tmp")  # reste d'un enregistrement interrompu
    provisoire.write_text(json.dumps(ACCES))
    assert mon_coffre.lire() == ACCES
    assert [f.name for f in mon_coffre.chemin.parent.iterdir()] == ["renault.json"]
    assert "jeton-secret" not in mon_coffre.chemin.read_text()
    assert mon_coffre.lire() == ACCES


def test_acces_en_clair_refuse_s_il_ne_peut_pas_etre_chiffre(mon_coffre):
    en_clair(mon_coffre)
    mon_coffre.cle.parent.write_text("un fichier à la place du dossier")
    with pytest.raises(OSError):
        mon_coffre.lire()
    assert json.loads(mon_coffre.chemin.read_text()) == ACCES  # rien n'est perdu


def test_changement_de_cle(mon_coffre, tmp_path):
    mon_coffre.ecrire(ACCES)
    volee = tmp_path / "volee"
    volee.write_bytes(mon_coffre.cle.read_bytes())
    volee.chmod(0o600)
    mon_coffre.changer_cle()
    assert mon_coffre.lire() == ACCES
    with pytest.raises(CoffreError):
        Coffre(mon_coffre.chemin, volee).lire()
    assert volee.read_text().strip() not in mon_coffre.cle.read_text()


@pytest.mark.parametrize("ecriture", [1, 2, 3])
def test_changement_de_cle_interrompu(mon_coffre, monkeypatch, ecriture):
    # Coupure de courant ou disque plein : l'accès reste lisible, et recommencer suffit
    mon_coffre.ecrire(ACCES)
    vraie, appels = coffre.enregistrer, []

    def coupure(chemin, texte):
        appels.append(chemin)
        if len(appels) == ecriture:
            raise OSError("disque plein")
        vraie(chemin, texte)

    with monkeypatch.context() as m:
        m.setattr(coffre, "enregistrer", coupure)
        with pytest.raises(OSError):
            mon_coffre.changer_cle()
    assert mon_coffre.lire() == ACCES
    mon_coffre.changer_cle()
    assert mon_coffre.lire() == ACCES and len(mon_coffre.cle.read_text().split()) == 1


def test_changement_de_cle_refuse_si_l_acces_est_illisible(mon_coffre, tmp_path):
    mon_coffre.ecrire(ACCES)
    autre = Coffre(mon_coffre.chemin, tmp_path / "autre")
    autre.preparer()
    avant = autre.cle.read_text()
    with pytest.raises(CoffreError):
        autre.changer_cle()
    assert autre.cle.read_text() == avant and mon_coffre.lire() == ACCES


def test_commande_pour_changer_de_cle(mon_coffre, monkeypatch, capsys):
    monkeypatch.setenv("RETRO_COFFRE", str(mon_coffre.chemin))
    monkeypatch.setenv("RETRO_CLE", str(mon_coffre.cle))
    assert cle.main() == 0  # avant toute connexion
    mon_coffre.ecrire(ACCES)
    avant = mon_coffre.cle.read_text()
    assert cle.main() == 0
    assert mon_coffre.cle.read_text() != avant and mon_coffre.lire() == ACCES
    mon_coffre.cle.unlink()
    assert cle.main() == 1
    sortie = capsys.readouterr().out
    assert "introuvable" in sortie and "jeton-secret" not in sortie and avant.strip() not in sortie
