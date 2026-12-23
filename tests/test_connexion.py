"""À quel compte Rétro va l'accès My Renault. La connexion elle-même est remplacée : rien n'est envoyé à Renault."""

import sys

import pytest

from retro import coffre, connexion
from retro.base import Base


@pytest.fixture
def lancer(tmp_path, monkeypatch):
    """Lance « python -m retro.connexion » avec ces comptes Rétro, en tapant ces réponses."""

    async def fausse_connexion(locale):
        return {"locale": locale, "login_token": "nouveau"}

    monkeypatch.setattr(connexion, "connecter", fausse_connexion)
    monkeypatch.setattr(sys, "argv", ["connexion"])
    monkeypatch.setenv("RETRO_BASE", str(tmp_path / "b.sqlite"))
    monkeypatch.setenv("RETRO_COFFRE", str(tmp_path / "secrets" / "renault.json"))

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

    return lancer


@pytest.fixture
def acces(tmp_path):
    chemin = tmp_path / "secrets" / "renault.json"
    return lambda: coffre.lire(chemin) if chemin.exists() else None


def test_compte_toujours_demande(lancer, acces, capsys):
    assert lancer(["retro-un", "retro-deux"], "2") == 0
    assert acces() == {"locale": "fr_FR", "login_token": "nouveau", "compte": "retro-deux"}
    assert "retro-deux" in capsys.readouterr().out.splitlines()[-1]  # rappelé à la fin


def test_testeur_sans_compte_ne_prend_pas_celui_d_un_autre(lancer, acces, tmp_path):
    # Même s'il n'y a qu'un compte : ses voitures iraient chez quelqu'un d'autre
    coffre.ecrire(tmp_path / "secrets" / "renault.json", {"locale": "fr_FR", "login_token": "ancien", "compte": "retro-un"})
    with pytest.raises(SystemExit, match="créez"):
        lancer(["retro-un"], "")
    assert acces()["login_token"] == "ancien"


def test_rien_sans_compte_retro(lancer, acces, tmp_path):
    with pytest.raises(SystemExit, match="créez"):
        lancer([])
    assert acces() is None and not (tmp_path / "b.sqlite").exists()


@pytest.mark.parametrize(("reponse", "garde"), [("non", "retro-un"), ("oui", "retro-deux")])
def test_acces_d_un_autre_compte_remplace_seulement_apres_accord(lancer, acces, tmp_path, reponse, garde):
    coffre.ecrire(tmp_path / "secrets" / "renault.json", {"locale": "fr_FR", "login_token": "ancien", "compte": "retro-un"})
    assert lancer(["retro-un", "retro-deux"], "2", reponse) == (0 if reponse == "oui" else 1)
    assert acces()["compte"] == garde


def test_reconnexion_du_meme_compte_sans_avertissement(lancer, acces, tmp_path):
    coffre.ecrire(tmp_path / "secrets" / "renault.json", {"locale": "fr_FR", "login_token": "ancien", "compte": "retro-un"})
    assert lancer(["retro-un"], "1") == 0
    assert acces()["login_token"] == "nouveau"
