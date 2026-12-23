import pytest

from retro.reglages import Reglages


def test_valeurs_par_defaut(monkeypatch):
    for nom in ("RETRO_ADRESSE", "RETRO_BASE", "RETRO_COFFRE", "RETRO_INTERVALLE", "RETRO_PORT"):
        monkeypatch.delenv(nom, raising=False)
    reglages = Reglages.depuis_environnement()
    assert reglages.intervalle == 600
    assert reglages.port == 8000
    assert reglages.adresse == "127.0.0.1"  # sans comptes, l'API n'est jamais ouverte au réseau par défaut


def test_intervalle_trop_court_refuse(monkeypatch):
    monkeypatch.setenv("RETRO_INTERVALLE", "60")
    with pytest.raises(ValueError, match="300"):
        Reglages.depuis_environnement()
