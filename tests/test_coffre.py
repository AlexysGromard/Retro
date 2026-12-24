import json
import os
import sqlite3
import stat
from contextlib import closing

import pytest

from retro import cle, coffre
from retro.base import Base
from retro.coffre import Coffre, CoffreError, chiffrer, nommer

EXCLURE = coffre.exclure_des_sauvegardes  # remplacée dans les autres tests (conftest.py)
ACCES = {"locale": "fr_FR", "login_token": "jeton-secret"}


@pytest.fixture
def mon_coffre(tmp_path):
    base = Base(tmp_path / "b.sqlite")
    with base.cnx:
        base.cnx.executemany(
            "INSERT INTO utilisateurs (identifiant, identifiant_passkey, cree_le) VALUES (?, ?, 't0')",
            [("retro-un", b"1"), ("retro-deux", b"2")],
        )
    base.fermer()
    mon_coffre = Coffre(tmp_path / "b.sqlite", tmp_path / "ailleurs" / "cles")
    mon_coffre.preparer()
    return mon_coffre


def requete(coffre, texte, *valeurs):
    with closing(sqlite3.connect(coffre.base)) as cnx, cnx:
        return cnx.execute(texte, valeurs).fetchall()


def publique(coffre):
    return requete(coffre, "SELECT valeur FROM cle_publique")[0][0]


def deposer(coffre, utilisateur=1, compte="retro-un"):
    """Comme le site, qui n'a que la clé publique."""
    cle = publique(coffre)
    requete(
        coffre, "INSERT INTO connexions_renault (utilisateur_id, cle, acces, connectee_le) VALUES (?, ?, ?, 't0')",
        utilisateur, nommer(cle), chiffrer(cle, compte, ACCES),
    )


def ouvrir(coffre):
    base = Base(coffre.base)
    ouverts = {compte: coffre.ouvrir(compte, cle, acces) for _, _, compte, cle, acces in base.connexions()}
    base.fermer()
    return ouverts


def noms(coffre):
    return sorted(f.name for f in coffre.cles.iterdir())


def test_acces_ouvert_par_la_seule_cle_privee_rangee_a_part(mon_coffre):
    deposer(mon_coffre)
    assert ouvrir(mon_coffre) == {"retro-un": ACCES}
    (fichier,) = mon_coffre.cles.iterdir()
    assert stat.S_IMODE(fichier.stat().st_mode) == 0o600 and stat.S_IMODE(mon_coffre.cles.stat().st_mode) == 0o700
    base = b"".join(f.read_bytes() for f in mon_coffre.base.parent.glob("b.sqlite*"))
    assert b"jeton-secret" not in base
    assert bytes.fromhex(fichier.read_text()) not in base and fichier.read_text().encode() not in base


def test_acces_d_un_autre_compte_inutilisable(mon_coffre):
    # Quelqu'un qui peut modifier la base s'attribue l'accès, donc la voiture, d'un autre
    deposer(mon_coffre)
    requete(mon_coffre, "UPDATE connexions_renault SET utilisateur_id = 2")
    with pytest.raises(CoffreError, match="ne s'ouvre pas"):
        ouvrir(mon_coffre)


@pytest.mark.parametrize("abimer", [lambda a: a[:-1] + bytes([a[-1] ^ 1]), lambda a: b"", lambda a: a[:20]])
def test_acces_abime_refuse(mon_coffre, abimer):
    deposer(mon_coffre)
    ((acces,),) = requete(mon_coffre, "SELECT acces FROM connexions_renault")
    requete(mon_coffre, "UPDATE connexions_renault SET acces = ?", abimer(acces))
    with pytest.raises(CoffreError, match="ne s'ouvre pas"):
        ouvrir(mon_coffre)


def test_cle_gardee_d_un_lancement_a_l_autre(mon_coffre):
    avant = noms(mon_coffre), publique(mon_coffre)
    mon_coffre.preparer()
    assert (noms(mon_coffre), publique(mon_coffre)) == avant


def test_cle_perdue_puis_remise_en_place(mon_coffre, tmp_path):
    # Dossier ou volume oublié au lancement : rien n'est effacé, et de nouvelles connexions sont possibles
    deposer(mon_coffre)
    mon_coffre.cles.rename(tmp_path / "rangees")
    mon_coffre.preparer()
    deposer(mon_coffre, 2, "retro-deux")
    with pytest.raises(CoffreError, match="introuvable"):
        ouvrir(mon_coffre)
    for fichier in (tmp_path / "rangees").iterdir():
        fichier.rename(mon_coffre.cles / fichier.name)
    assert ouvrir(mon_coffre) == {"retro-un": ACCES, "retro-deux": ACCES}


def test_cle_lisible_par_d_autres_refusee(mon_coffre):
    deposer(mon_coffre)
    (fichier,) = mon_coffre.cles.iterdir()
    fichier.chmod(0o644)
    with pytest.raises(CoffreError, match="chmod 600"):
        ouvrir(mon_coffre)


@pytest.mark.parametrize("contenu", ["", "pas une clé", "ab", "12" * 32], ids=["vide", "texte", "courte", "autre clé"])
def test_cle_abimee_expliquee(mon_coffre, contenu):
    deposer(mon_coffre)
    (fichier,) = mon_coffre.cles.iterdir()
    fichier.write_text(contenu)
    with pytest.raises(CoffreError, match="abîmée"):
        ouvrir(mon_coffre)


@pytest.mark.parametrize("nom", ["../../etc/passwd", "", "0" * 16])
def test_nom_de_cle_trafique_dans_la_base(mon_coffre, nom):
    deposer(mon_coffre)
    requete(mon_coffre, "UPDATE connexions_renault SET cle = ?", nom)
    with pytest.raises(CoffreError, match="inattendu"):
        ouvrir(mon_coffre)


# Changement de clé


@pytest.fixture
def changer(mon_coffre, monkeypatch):
    monkeypatch.setenv("RETRO_BASE", str(mon_coffre.base))
    monkeypatch.setenv("RETRO_CLES", str(mon_coffre.cles))
    return cle.main


def test_changer_de_cle(mon_coffre, changer, capsys):
    deposer(mon_coffre)
    deposer(mon_coffre, 2, "retro-deux")
    ancienne, ((copie,),) = noms(mon_coffre), requete(mon_coffre, "SELECT acces FROM connexions_renault WHERE utilisateur_id = 1")
    assert changer() == 0
    assert noms(mon_coffre) != ancienne and len(noms(mon_coffre)) == 1
    assert ouvrir(mon_coffre) == {"retro-un": ACCES, "retro-deux": ACCES}
    with pytest.raises(CoffreError):  # une copie volée de la base ne s'ouvre plus
        mon_coffre.ouvrir("retro-un", noms(mon_coffre)[0], copie)
    assert nommer(publique(mon_coffre)) == noms(mon_coffre)[0]  # le site utilise la nouvelle
    assert "jeton-secret" not in capsys.readouterr().out


def test_changer_de_cle_efface_les_anciens_acces_des_fichiers(mon_coffre, changer, caplog):
    """Sinon, avec l'ancienne clé, une copie de la base faite plus tard les ouvrirait encore."""
    site = Base(mon_coffre.base)  # Rétro tourne : SQLite ne vide pas le journal tout seul
    deposer(mon_coffre)
    ((ancien,),) = requete(mon_coffre, "SELECT acces FROM connexions_renault")
    fichiers = [f for f in mon_coffre.base.parent.iterdir() if f.is_file()]
    assert any(ancien in f.read_bytes() for f in fichiers)
    assert changer() == 0
    assert not any(ancien in f.read_bytes() for f in fichiers) and not caplog.text
    lecture = site.cnx.execute("SELECT 1 FROM utilisateurs")  # une lecture en cours empêche de vider le journal
    assert lecture.fetchone() and changer() == 0
    assert "relancez" in caplog.text
    lecture.close()
    site.fermer()


def test_cle_changee_meme_si_le_journal_ne_se_vide_pas(mon_coffre, changer, monkeypatch, capsys, caplog):
    """Disque plein, par exemple : le changement est déjà enregistré, l'ancienne clé doit donc disparaître."""
    deposer(mon_coffre)
    ancienne = noms(mon_coffre)

    class EnPanne(sqlite3.Connection):
        def execute(self, texte, *valeurs):
            if "wal_checkpoint" in texte:
                raise sqlite3.OperationalError("database or disk is full")
            return super().execute(texte, *valeurs)

    vraie = sqlite3.connect
    monkeypatch.setattr(coffre.sqlite3, "connect", lambda *a, **k: vraie(*a, **k, factory=EnPanne))
    assert changer() == 0
    monkeypatch.undo()
    assert "Clé changée" in capsys.readouterr().out and "relancez" in caplog.text
    assert len(noms(mon_coffre)) == 1 and noms(mon_coffre) != ancienne
    assert ouvrir(mon_coffre) == {"retro-un": ACCES}


def test_changer_de_cle_garde_celle_d_un_acces_illisible(mon_coffre, changer, tmp_path, capsys):
    deposer(mon_coffre)
    (perdue,) = mon_coffre.cles.iterdir()
    perdue.rename(tmp_path / "rangee")
    mon_coffre.preparer()
    deposer(mon_coffre, 2, "retro-deux")
    assert changer() == 1 and "1 accès" in capsys.readouterr().out
    (tmp_path / "rangee").rename(perdue)
    assert changer() == 0
    assert ouvrir(mon_coffre) == {"retro-un": ACCES, "retro-deux": ACCES}


def test_aucune_connexion_pendant_le_changement_de_cle(mon_coffre, changer, monkeypatch):
    # Elle serait chiffrée avec la clé qui va être supprimée
    vraie, refus = coffre.enregistrer, []

    def ecrire_en_meme_temps(*arguments):
        vraie(*arguments)
        with closing(sqlite3.connect(mon_coffre.base, timeout=0)) as cnx:
            try:
                cnx.execute("DELETE FROM connexions_renault")
            except sqlite3.OperationalError as exc:
                refus.append(exc.sqlite_errorname)

    monkeypatch.setattr(coffre, "enregistrer", ecrire_en_meme_temps)
    assert changer() == 0 and refus == ["SQLITE_BUSY"]


@pytest.mark.parametrize("moment", ["enregistrer", "chiffrer"])
def test_panne_pendant_le_changement(mon_coffre, changer, monkeypatch, capsys, moment):
    deposer(mon_coffre)

    def panne(*_):
        raise OSError("disque plein")

    with monkeypatch.context() as m:
        m.setattr(coffre, moment, panne)
        assert changer() == 1 or moment == "chiffrer"
    assert ouvrir(mon_coffre) == {"retro-un": ACCES}
    mon_coffre.preparer()
    assert ouvrir(mon_coffre) == {"retro-un": ACCES}


def test_changer_sans_base_n_en_cree_pas(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("RETRO_BASE", str(tmp_path / "faute" / "b.sqlite"))
    assert cle.main() == 1 and not (tmp_path / "faute").exists()


# Fichiers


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


def test_ecriture_ratee_ne_laisse_pas_la_cle(tmp_path, monkeypatch):
    def plein(*_):
        raise OSError("disque plein")

    monkeypatch.setattr(coffre.os, "fsync", plein)
    dossier = tmp_path / "cles"
    dossier.mkdir()
    with pytest.raises(OSError):
        coffre.enregistrer(dossier / "x", "secret")
    assert list(dossier.iterdir()) == []


def test_ancien_acces_signale_mais_jamais_supprime(mon_coffre, caplog):
    ancienne = mon_coffre.cles / "0123456789abcdef"
    ancienne.write_text("clé d'une version précédente")
    mon_coffre.preparer()
    assert "ne sert plus" in caplog.text and str(ancienne) in caplog.text
    mon_coffre.changer_cle()
    assert ancienne.exists()


def test_cles_exclues_des_sauvegardes_du_mac_une_seule_fois(tmp_path, monkeypatch, caplog):
    commandes = []
    monkeypatch.setattr(coffre, "exclure_des_sauvegardes", EXCLURE)
    monkeypatch.setattr(coffre.sys, "platform", "darwin")
    monkeypatch.setattr(coffre.subprocess, "run", lambda commande, **_: commandes.append(commande))
    Base(tmp_path / "b.sqlite").fermer()
    un = Coffre(tmp_path / "b.sqlite", tmp_path / "cles")
    un.preparer()
    un.preparer()
    assert commandes == [["/usr/bin/tmutil", "addexclusion", str(tmp_path / "cles")]]

    def panne(*_, **__):
        raise OSError

    monkeypatch.setattr(coffre.subprocess, "run", panne)
    Coffre(tmp_path / "b.sqlite", tmp_path / "autres").preparer()
    assert "sauvegardes" in caplog.text and str(tmp_path / "autres") in caplog.text


def test_format_lisible_sans_retro(mon_coffre):
    # RFC 9180, sans rien d'inventé : une autre bibliothèque saurait ouvrir un accès
    chiffre = chiffrer(publique(mon_coffre), "retro-un", ACCES)
    assert len(chiffre) == 32 + len(json.dumps(ACCES)) + 16
