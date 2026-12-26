"""Totaux affichés à la personne qui administre Rétro."""

import sqlite3
import time
from datetime import UTC, datetime

import pytest

from retro.base import Base
from retro.statistiques import compter, main

JOUR = 24 * 3600


def il_y_a(jours):
    return datetime.fromtimestamp(int(time.time() - jours * JOUR), UTC).isoformat()


@pytest.fixture
def chemin(tmp_path, monkeypatch):
    chemin = tmp_path / "Rétro #1?" / "b.sqlite"  # une adresse que SQLite lirait mal si elle n'était pas protégée
    base = Base(chemin)
    with base.cnx as cnx:
        # Créé, puis connecté pour la dernière fois, puis venu pour la dernière fois, il y a tant de jours
        for n, (cree, connecte, venu) in enumerate([(1, 1, 1), (90, 5, None), (90, 25, 6), (90, 20, None), (90, 60, 45), (90, None, None)], 1):
            cnx.execute(
                "INSERT INTO utilisateurs (id, identifiant, identifiant_passkey, cree_le) VALUES (?, ?, ?, ?)",
                (n, f"retro-secret{n}", bytes([n]), il_y_a(cree)),
            )
            cnx.execute(
                "INSERT INTO passkeys (id, utilisateur_id, identifiant_cle, cle_publique, compteur, creee_le, nom, utilisee_le) "
                "VALUES (?, ?, ?, x'00', 0, ?, 'Nom secret', ?)",
                (n, n, bytes([n]), il_y_a(cree), connecte and il_y_a(connecte)),
            )
            if venu:
                quand = int(time.time()) - venu * JOUR
                cnx.execute("INSERT INTO sessions VALUES (?, ?, ?, ?, ?)", (bytes([n]), n, quand, quand, n))
        # Une voiture suivie par deux comptes, une seconde, une que personne n'a choisie, et une décochée
        cnx.executemany(
            "INSERT INTO vehicules (utilisateur_id, vin, ajoute_le, suivi) VALUES (?, ?, '', ?)",
            [(1, "VF1SECRET1", 1), (2, "VF1SECRET1", 1), (3, "VF1SECRET2", 1), (3, "VF1SECRET3", None), (4, "VF1SECRET4", 0)],
        )
        cnx.executemany(
            "INSERT INTO connexions_renault (utilisateur_id, statut, cle, connectee_le) VALUES (?, ?, '', '')",
            [(1, "active"), (2, "active"), (3, "a_valider"), (4, "a_reconnecter")],
        )
    base.fermer()
    monkeypatch.setenv("RETRO_BASE", str(chemin))
    return chemin


def test_totaux(chemin):
    assert list(compter(chemin).values()) == [6, 3, 4, 2, 2, 1, 1]


def test_rien_de_personnel_ni_de_modifie(chemin, capsys):
    avant = chemin.read_bytes()
    assert main() == 0
    sortie = capsys.readouterr().out
    assert "Comptes créés" in sortie and "secret" not in sortie.lower()
    assert chemin.read_bytes() == avant


def test_pendant_que_retro_ecrit(chemin):
    ecrivain = sqlite3.connect(chemin)
    ecrivain.execute("BEGIN IMMEDIATE")
    ecrivain.execute("DELETE FROM connexions_renault")
    assert compter(chemin)["Accès My Renault actifs"] == 2
    ecrivain.close()


def test_base_absente_pas_creee(tmp_path, monkeypatch):
    monkeypatch.setenv("RETRO_BASE", str(tmp_path / "absente.sqlite"))
    with pytest.raises(SystemExit, match="Aucune base"):
        main()
    assert list(tmp_path.iterdir()) == []


def test_base_d_une_ancienne_version(tmp_path, monkeypatch):
    chemin = tmp_path / "vieille.sqlite"
    cnx = sqlite3.connect(chemin)
    cnx.execute("CREATE TABLE vehicules (id INTEGER, vin TEXT)")
    cnx.close()
    monkeypatch.setenv("RETRO_BASE", str(chemin))
    with pytest.raises(SystemExit, match="Base illisible"):
        main()
