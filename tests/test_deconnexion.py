"""Fermeture des sessions My Renault. Renault est remplacé : rien ne sort de l'ordinateur."""

import asyncio

import pytest
from renault_api.exceptions import NotAuthenticatedException
from renault_api.gigya.exceptions import GigyaResponseException

from retro import deconnexion, renault
from retro.base import Base
from retro.coffre import Coffre, chiffrer, nommer


@pytest.fixture
def lancer(tmp_path, monkeypatch):
    """Lance la commande. `reponses` : ce que Renault répond à chaque contrôle du jeton, None s'il l'accepte."""

    def lancer(accord, reponses, enregistre=True, fermeture=None):
        coffre = Coffre(tmp_path / "b.sqlite", tmp_path / "cles")
        monkeypatch.setenv("RETRO_BASE", str(coffre.base))
        monkeypatch.setenv("RETRO_CLES", str(coffre.cles))
        base = Base(coffre.base)
        coffre.preparer()
        with base.cnx:
            ((cle,),) = base.cnx.execute("SELECT valeur FROM cle_publique")
            for numero, compte, jeton in ((1, "retro-autre", "jeton-d-un-autre"), (2, "retro-un", "jeton-secret")):
                base.cnx.execute("INSERT INTO utilisateurs (id, identifiant, identifiant_passkey, cree_le) VALUES (?, ?, ?, 't0')", (numero, compte, compte.encode()))
                if enregistre:
                    acces = chiffrer(cle, compte, {"locale": "fr_FR", "login_token": jeton})
                    base.cnx.execute(
                        "INSERT INTO connexions_renault (utilisateur_id, cle, acces, connectee_le) VALUES (?, ?, ?, 't0')",
                        (numero, nommer(cle), acces),
                    )
        base.fermer()
        reponses_tapees = iter(["2", accord])
        monkeypatch.setattr("builtins.input", lambda _: next(reponses_tapees))
        monkeypatch.setattr(deconnexion, "DELAI_ESSAI", 0)
        suite, demandes = iter(reponses), []

        async def fermer(web, locale, jeton):
            demandes.append((locale, jeton))
            if fermeture:
                raise fermeture

        async def comptes(self):
            code = next(suite)
            if code:
                raise NotAuthenticatedException("Authentication expired.") from GigyaResponseException(code, "jeton-secret")
            return []

        monkeypatch.setattr(deconnexion, "fermer_les_sessions", fermer)
        monkeypatch.setattr(deconnexion.RenaultClient, "get_api_accounts", comptes)
        return deconnexion.main(), demandes

    return lancer


FAITE = [("fr_FR", "jeton-secret")]


@pytest.mark.parametrize(
    ("reponses", "code", "message"),
    [
        ([403005], 0, "sont fermées"),
        ([None, 403013], 0, "sont fermées"),  # l'annulation peut mettre un moment
        ([None] * deconnexion.ESSAIS, 1, "Mot de passe oublié"),
        ([403048], 1, "Mot de passe oublié"),  # une panne ne prouve pas que le jeton est annulé
    ],
)
def test_ne_dit_ferme_que_si_renault_refuse_le_jeton(lancer, capsys, reponses, code, message):
    assert lancer("oui", reponses) == (code, FAITE)
    sortie = capsys.readouterr().out
    assert message in sortie and "jeton-secret" not in sortie
    assert code == 0 or "sont fermées" not in sortie


def test_rien_sans_accord(lancer):
    assert lancer("non", []) == (1, [])


def test_rien_sans_acces_enregistre(lancer, capsys):
    assert lancer("oui", [], enregistre=False) == (1, [])
    assert "Mot de passe oublié" in capsys.readouterr().out


@pytest.mark.parametrize("panne", [GigyaResponseException(403005, "jeton-secret"), TimeoutError()])
def test_echec_de_la_demande_explique(lancer, capsys, panne):
    assert lancer("oui", [], fermeture=panne) == (1, FAITE)
    sortie = capsys.readouterr().out
    assert "Mot de passe oublié" in sortie and "jeton-secret" not in sortie


def test_demande_envoyee_a_renault(monkeypatch):
    envois = []

    async def requete(web, methode, adresse, *, data, schema):
        envois.append((methode, adresse.rsplit("/", 1)[1], data["login_token"], bool(data["ApiKey"])))

    monkeypatch.setattr(renault.gigya, "request", requete)
    asyncio.run(deconnexion.fermer_les_sessions(None, "fr_FR", "jeton"))
    assert envois == [("POST", "accounts.logout", "jeton", True)]
