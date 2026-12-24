"""À quel compte Rétro va l'accès My Renault. La connexion elle-même est remplacée : rien n'est envoyé à Renault."""

import sys

import pytest

from retro import connexion
from retro.base import Base
from retro.coffre import Coffre


@pytest.fixture
def coffre(tmp_path):
    return Coffre(tmp_path / "secrets" / "renault.json", tmp_path / "ailleurs" / "cles")


@pytest.fixture
def lancer(tmp_path, monkeypatch, coffre):
    """Lance « python -m retro.connexion » avec ces comptes Rétro, en tapant ces réponses."""

    async def fausse_connexion(locale):
        connexions.append(locale)
        return {"locale": locale, "login_token": "nouveau"}

    connexions = []
    monkeypatch.setattr(connexion, "connecter", fausse_connexion)
    monkeypatch.setattr(sys, "argv", ["connexion"])
    monkeypatch.setenv("RETRO_BASE", str(tmp_path / "b.sqlite"))
    monkeypatch.setenv("RETRO_COFFRE", str(coffre.chemin))
    monkeypatch.setenv("RETRO_CLES", str(coffre.cles))

    def lancer(comptes, *reponses):
        if comptes:
            base = Base(tmp_path / "b.sqlite")
            with base.cnx:
                base.cnx.executemany(
                    "INSERT INTO utilisateurs (identifiant, identifiant_passkey, cree_le) VALUES (?, ?, 't0')",
                    [(c, c.encode()) for c in comptes],
                )
            base.fermer()
        reponses = iter(reponses)
        monkeypatch.setattr("builtins.input", lambda _: next(reponses))
        return connexion.main()

    lancer.connexions = connexions
    return lancer


@pytest.fixture
def acces(coffre):
    return lambda: coffre.lire() if coffre.chemin.exists() else None


def test_compte_toujours_demande(lancer, acces, capsys):
    assert lancer(["retro-un", "retro-deux"], "2") == 0
    assert acces() == {"locale": "fr_FR", "login_token": "nouveau", "compte": "retro-deux"}
    assert "retro-deux" in capsys.readouterr().out.splitlines()[-1]  # rappelé à la fin


def test_testeur_sans_compte_ne_prend_pas_celui_d_un_autre(lancer, acces, coffre):
    # Même s'il n'y a qu'un compte : ses voitures iraient chez quelqu'un d'autre
    coffre.ecrire({"locale": "fr_FR", "login_token": "ancien", "compte": "retro-un"})
    with pytest.raises(SystemExit, match="créez"):
        lancer(["retro-un"], "")
    assert acces()["login_token"] == "ancien"


def test_rien_sans_compte_retro(lancer, acces, tmp_path):
    with pytest.raises(SystemExit, match="créez"):
        lancer([])
    assert acces() is None and not (tmp_path / "b.sqlite").exists()


@pytest.mark.parametrize(("reponse", "garde"), [("non", "retro-un"), ("oui", "retro-deux")])
def test_acces_d_un_autre_compte_remplace_seulement_apres_accord(lancer, acces, coffre, reponse, garde):
    coffre.ecrire({"locale": "fr_FR", "login_token": "ancien", "compte": "retro-un"})
    assert lancer(["retro-un", "retro-deux"], "2", reponse) == (0 if reponse == "oui" else 1)
    assert acces()["compte"] == garde


def test_reconnexion_du_meme_compte_sans_avertissement(lancer, acces, coffre):
    coffre.ecrire({"locale": "fr_FR", "login_token": "ancien", "compte": "retro-un"})
    assert lancer(["retro-un"], "1") == 0
    assert acces()["login_token"] == "nouveau"


@pytest.mark.parametrize(("reponse", "jeton"), [("non", "ancien"), ("oui", "nouveau")])
def test_cle_perdue_l_acces_est_remplace_seulement_apres_accord(lancer, coffre, capsys, reponse, jeton):
    # Il appartient peut-être à quelqu'un d'autre, et sa clé peut encore être remise en place
    coffre.ecrire({"locale": "fr_FR", "login_token": "ancien", "compte": "retro-un"})
    (cle,) = coffre.cles.iterdir()
    contenu = cle.read_text()
    cle.unlink()
    assert lancer(["retro-un", "retro-deux"], "2", reponse) == (0 if reponse == "oui" else 1)
    assert "autre compte" in capsys.readouterr().out
    if reponse == "non":
        cle.touch(0o600)
        cle.write_text(contenu)
    assert coffre.lire()["login_token"] == jeton


@pytest.mark.parametrize("en_clair", [False, True], ids=["premier accès", "accès en clair"])
def test_mot_de_passe_jamais_demande_si_l_acces_ne_peut_pas_etre_chiffre(lancer, coffre, capsys, en_clair):
    if en_clair:
        coffre.chemin.parent.mkdir()
        coffre.chemin.touch(0o600)
        coffre.chemin.write_text('{"locale": "fr_FR", "login_token": "ancien"}')
    coffre.cles.parent.write_text("un fichier à la place du dossier")
    assert lancer(["retro-un"], "1") == 1
    assert lancer.connexions == [] and coffre.chemin.exists() == en_clair
    assert "chiffré" in capsys.readouterr().out
