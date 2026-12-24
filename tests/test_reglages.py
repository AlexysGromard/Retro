from pathlib import Path

import pytest

from retro.reglages import Mentions, Reglages


def test_valeurs_par_defaut(monkeypatch):
    for nom in ("RETRO_ADRESSE", "RETRO_BASE", "RETRO_CLES", "RETRO_INTERVALLE", "RETRO_ORIGINE", "RETRO_PORT"):
        monkeypatch.delenv(nom, raising=False)
    reglages = Reglages.depuis_environnement()
    assert reglages.intervalle == 300
    assert reglages.port == 8000
    assert reglages.adresse == "127.0.0.1"  # l'API n'est jamais ouverte au réseau par défaut
    assert reglages.origine == "http://localhost:8000"
    # Une copie du dossier du projet ne doit pas emporter la clé
    assert not reglages.cles.resolve().is_relative_to(Path(__file__).parents[1])


def test_intervalle_trop_court_refuse(monkeypatch):
    monkeypatch.setenv("RETRO_INTERVALLE", "60")
    with pytest.raises(ValueError, match="300"):
        Reglages.depuis_environnement()


def test_adresse_du_site_suit_le_port_ou_le_domaine(monkeypatch):
    monkeypatch.delenv("RETRO_ORIGINE", raising=False)
    monkeypatch.setenv("RETRO_PORT", "8080")
    assert Reglages.depuis_environnement().origine == "http://localhost:8080"
    monkeypatch.setenv("RETRO_ORIGINE", "https://retro.exemple.fr")
    assert Reglages.depuis_environnement().origine == "https://retro.exemple.fr"


def test_port_habituel_absent_de_l_adresse_comme_dans_le_navigateur(monkeypatch):
    monkeypatch.delenv("RETRO_ORIGINE", raising=False)
    monkeypatch.setenv("RETRO_PORT", "80")
    assert Reglages.depuis_environnement().origine == "http://localhost"
    monkeypatch.setenv("RETRO_ORIGINE", "https://retro.exemple.fr:443")
    assert Reglages.depuis_environnement().origine == "https://retro.exemple.fr"


@pytest.mark.parametrize("adresse", ["http://retro.exemple.fr", "https://retro.exemple.fr/", "http://127.0.0.1:8000", "https://192.168.1.4"])
def test_adresse_du_site_inutilisable_avec_des_passkeys_refusee(monkeypatch, adresse):
    monkeypatch.setenv("RETRO_ORIGINE", adresse)
    with pytest.raises(ValueError, match="RETRO_ORIGINE"):
        Reglages.depuis_environnement()


def test_mentions(monkeypatch):
    for nom in ("RESPONSABLE", "CONTACT", "HEBERGEUR"):
        monkeypatch.delenv(f"RETRO_{nom}", raising=False)
    assert Reglages.depuis_environnement().mentions == Mentions("", "", "")
    monkeypatch.setenv("RETRO_RESPONSABLE", " Camille Exemple ")
    monkeypatch.setenv("RETRO_CONTACT", "retro@exemple.fr")
    assert Reglages.depuis_environnement().mentions == Mentions("Camille Exemple", "retro@exemple.fr", "")
