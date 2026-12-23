import os
import stat

import pytest

from retro import coffre


def test_fichier_cree_lisible_par_le_seul_proprietaire(tmp_path):
    chemin = tmp_path / "secrets" / "renault.json"
    coffre.ecrire(chemin, {"login_token": "jeton"})
    assert stat.S_IMODE(chemin.stat().st_mode) == 0o600
    assert stat.S_IMODE(chemin.parent.stat().st_mode) == 0o700
    assert coffre.lire(chemin) == {"login_token": "jeton"}


def test_fichier_lisible_par_d_autres_refuse(tmp_path):
    chemin = tmp_path / "renault.json"
    coffre.ecrire(chemin, {"login_token": "jeton"})
    os.chmod(chemin, 0o644)
    with pytest.raises(coffre.CoffreError, match="chmod 600"):
        coffre.lire(chemin)


def test_fichier_absent(tmp_path):
    with pytest.raises(coffre.CoffreError, match="retro.connexion"):
        coffre.lire(tmp_path / "absent.json")


@pytest.mark.parametrize("contenu", ["", '{"login_token": "jet'], ids=["vide", "tronqué"])
def test_fichier_abime(tmp_path, contenu):
    chemin = tmp_path / "renault.json"
    coffre.ecrire(chemin, {})
    chemin.write_text(contenu)
    with pytest.raises(coffre.CoffreError, match="retro.connexion"):
        coffre.lire(chemin)
