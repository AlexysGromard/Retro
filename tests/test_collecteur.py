import asyncio
import sqlite3
import time
from types import SimpleNamespace

import aiohttp
import pytest
from marshmallow import ValidationError
from renault_api.exceptions import NotAuthenticatedException, RenaultException
from renault_api.gigya.exceptions import GigyaResponseException
from renault_api.kamereon.exceptions import (
    FailedForwardException,
    KamereonResponseException,
    QuotaLimitException,
    ResourceNotFoundException,
)

from retro import collecteur as module
from retro.base import Base
from retro.coffre import Coffre
from retro.collecteur import DELAI_LISTE, AccesExpire, Collecteur, tourner
from retro.reglages import Reglages


class FauxVehicule:
    """Véhicule factice : n'expose que des lectures, comme le collecteur doit s'y limiter."""

    def __init__(self, vin, cockpit=None, position=None):
        self.vin = vin
        self.cockpit, self.position = cockpit, position
        self.details = SimpleNamespace(
            get_model_label=lambda: "Clio", get_model_code=lambda: "CL61VP", get_energy_code=lambda: "GASLN"
        )
        self.appels = 0
        self.panne = None  # erreur levée par toutes les lectures

    async def get_details(self):
        return self.details

    async def get_cockpit(self):
        self.appels += 1
        if self.panne:
            raise self.panne
        if self.cockpit is None:
            raise ResourceNotFoundException("err.func.wired.notFound", "absent")
        return self.cockpit

    async def get_location(self):
        if self.panne:
            raise self.panne
        if self.position is None:
            raise ResourceNotFoundException("err.func.wired.notFound", "absent")
        return self.position

    def __getattr__(self, nom):
        raise AssertionError(f"Le collecteur ne doit pas appeler {nom}")


class FauxCompte:
    def __init__(self, vehicules):
        self.vehicules = vehicules

    async def get_api_vehicles(self):
        return self.vehicules


class FauxClient:
    def __init__(self, vehicules, erreur=None):
        self.vehicules, self.erreur, self.listes = vehicules, erreur, 0

    async def get_api_accounts(self):
        if self.erreur:
            raise self.erreur
        self.listes += 1
        return [FauxCompte(self.vehicules)]


COCKPIT = SimpleNamespace(totalMileage=5689, fuelAutonomy=176, fuelQuantity=9)
POSITION = SimpleNamespace(gpsLatitude=47.2, gpsLongitude=-1.5, lastUpdateTime="2026-12-09T08:00:00Z")


def ouvrir(tmp_path, *identifiants):
    """Base avec un compte Rétro, numéro 1, ou avec ceux qui sont indiqués."""
    base = Base(tmp_path / "b.sqlite")
    with base.cnx:
        base.cnx.executemany(
            "INSERT INTO utilisateurs (identifiant, identifiant_passkey, cree_le) VALUES (?, ?, 't0')",
            [(i, i.encode()) for i in identifiants or ["retro-abc234"]],
        )
    return base


def releves(base):
    return base.cnx.execute("SELECT kilometrage, latitude, autonomie FROM releves").fetchall()


def test_releve_enregistre_puis_deduplique(tmp_path):
    base = ouvrir(tmp_path)
    collecteur = Collecteur(FauxClient([FauxVehicule("VF1ATEST000001234", COCKPIT, POSITION)]), base, 1)
    asyncio.run(collecteur.cycle(0))
    asyncio.run(collecteur.cycle(600))
    assert releves(base) == [(5689, 47.2, 176)]


def test_vehicule_sans_donnees_ignore_sans_bloquer_les_autres(tmp_path, caplog):
    base = ouvrir(tmp_path)
    twingo = FauxVehicule("VF1BTEST000004321")
    client = FauxClient([twingo, FauxVehicule("VF1ATEST000001234", COCKPIT, POSITION)])
    collecteur = Collecteur(client, base, 1)
    asyncio.run(collecteur.cycle(0))
    asyncio.run(collecteur.cycle(600))
    assert releves(base) == [(5689, 47.2, 176)]
    assert base.cnx.execute("SELECT vin FROM vehicules ORDER BY id").fetchall() == [
        ("VF1BTEST000004321",),  # connu, sans aucun relevé
        ("VF1ATEST000001234",),
    ]
    assert twingo.appels == 1  # pas de nouvel essai avant la prochaine liste
    asyncio.run(collecteur.cycle(DELAI_LISTE))
    assert twingo.appels == 2 and client.listes == 2
    assert "VF1BTEST000004321" not in caplog.text and "…4321" in caplog.text  # VIN complet jamais journalisé


def test_donnees_partielles_enregistrees(tmp_path):
    base = ouvrir(tmp_path)
    asyncio.run(Collecteur(FauxClient([FauxVehicule("VF1ATEST000001234", COCKPIT, None)]), base, 1).cycle(0))
    assert releves(base) == [(5689, None, 176)]


def test_acces_refuse_signale(tmp_path):
    client = FauxClient([], erreur=GigyaResponseException(403005, "Unauthorized user"))
    with pytest.raises(AccesExpire):
        asyncio.run(Collecteur(client, ouvrir(tmp_path), 1).cycle(0))


def test_autre_erreur_renault_remontee(tmp_path):
    client = FauxClient([], erreur=RenaultException("panne"))
    with pytest.raises(RenaultException):
        asyncio.run(Collecteur(client, ouvrir(tmp_path), 1).cycle(0))


@pytest.mark.parametrize(
    "panne",
    [
        FailedForwardException("err.tech.wired.kamereon-proxy", "panne"),
        QuotaLimitException("err.func.wired.overloaded", "quota"),
        KamereonResponseException("502000", "code inconnu"),
        aiohttp.ClientError(),
        TimeoutError(),
        # Réponses tronquées ou incomplètes, que renault-api ne transforme pas en RenaultException
        ValueError("response.accounts is None"),
        ValidationError("Not a valid number."),
    ],
    ids=lambda exc: type(exc).__name__,
)
def test_panne_passagere_reprise_au_cycle_suivant_sans_bloquer_les_autres(tmp_path, panne):
    base = ouvrir(tmp_path)
    clio = FauxVehicule("VF1ATEST000001234", COCKPIT, POSITION)
    autre = FauxVehicule("VF1CTEST000005678", COCKPIT, POSITION)
    collecteur = Collecteur(FauxClient([clio, autre]), base, 1)
    clio.panne = panne
    asyncio.run(collecteur.cycle(0))
    assert len(releves(base)) == 1  # l'autre véhicule est relevé
    clio.panne = None
    asyncio.run(collecteur.cycle(600))
    assert len(releves(base)) == 2


def test_vehicule_sans_services_connectes_ignore(tmp_path):
    twingo = FauxVehicule("VF1BTEST000004321")
    twingo.panne = KamereonResponseException("err.func.lkcd-authorization.failure", "refusé")
    collecteur = Collecteur(FauxClient([twingo]), ouvrir(tmp_path), 1)
    asyncio.run(collecteur.cycle(0))
    asyncio.run(collecteur.cycle(600))
    assert twingo.appels == 1


def test_acces_expire_pendant_un_releve_signale(tmp_path):
    clio = FauxVehicule("VF1ATEST000001234", COCKPIT, POSITION)
    collecteur = Collecteur(FauxClient([clio]), ouvrir(tmp_path), 1)
    asyncio.run(collecteur.cycle(0))
    clio.panne = NotAuthenticatedException("Authentication expired.")
    with pytest.raises(AccesExpire):
        asyncio.run(collecteur.cycle(600))
    clio.panne = None
    asyncio.run(collecteur.cycle(4200))
    assert clio.appels == 3


def test_nouvelle_connexion_prise_en_compte_sans_redemarrage(tmp_path, monkeypatch):
    ouvrir(tmp_path).fermer()
    coffre = Coffre(tmp_path / "secrets" / "renault.json", tmp_path / "cles")
    coffre.ecrire({"locale": "fr_FR", "login_token": "ancien"})
    monkeypatch.setattr(module, "DELAI_ACCES_REFUSE", 0)
    jetons = []

    async def scenario():
        arret = asyncio.Event()

        async def cycle(self, horloge):
            jetons.append(self.client.session.login_token)
            if len(jetons) == 1:
                coffre.ecrire({"locale": "fr_FR", "login_token": "nouveau"})
                raise AccesExpire
            arret.set()

        monkeypatch.setattr(Collecteur, "cycle", cycle)
        reglages = Reglages(base=tmp_path / "b.sqlite", coffre=coffre, intervalle=600)
        await asyncio.wait_for(tourner(reglages, arret), timeout=5)

    asyncio.run(scenario())
    assert jetons == ["ancien", "nouveau"]


def test_reconnexion_pour_un_autre_compte_repart_de_zero(tmp_path, monkeypatch):
    ouvrir(tmp_path, "retro-un", "retro-deux").fermer()
    coffre = Coffre(tmp_path / "secrets" / "renault.json", tmp_path / "cles")
    coffre.ecrire({"locale": "fr_FR", "login_token": "ancien", "compte": "retro-un"})
    monkeypatch.setattr(module, "DELAI_ACCES_REFUSE", 0)
    cycles = []

    async def scenario():
        arret = asyncio.Event()

        async def cycle(self, horloge):
            cycles.append((self.utilisateur, list(self.vehicules)))
            if len(cycles) == 1:
                coffre.ecrire({"locale": "fr_FR", "login_token": "nouveau", "compte": "retro-deux"})
                self.vehicules = ["véhicule de l'ancien compte"]
                raise AccesExpire
            arret.set()

        monkeypatch.setattr(Collecteur, "cycle", cycle)
        reglages = Reglages(base=tmp_path / "b.sqlite", coffre=coffre, intervalle=600)
        await asyncio.wait_for(tourner(reglages, arret), timeout=5)

    asyncio.run(scenario())
    assert cycles == [(1, []), (2, [])]  # ni la voiture ni le propriétaire d'avant


def test_connexion_attendue_puis_collecte_sans_redemarrage(tmp_path, monkeypatch, caplog):
    ouvrir(tmp_path).fermer()
    coffre = Coffre(tmp_path / "secrets" / "renault.json", tmp_path / "cles")
    monkeypatch.setattr(module, "DELAI_CONNEXION", 0.01)
    jetons = []

    async def scenario():
        arret = asyncio.Event()

        async def cycle(self, horloge):
            jetons.append(self.client.session.login_token)
            arret.set()

        monkeypatch.setattr(Collecteur, "cycle", cycle)
        reglages = Reglages(base=tmp_path / "b.sqlite", coffre=coffre, intervalle=600)
        collecte = asyncio.create_task(tourner(reglages, arret))
        await asyncio.sleep(0.2)
        assert not collecte.done()
        coffre.ecrire({"locale": "fr_FR", "login_token": "jeton"})
        await asyncio.wait_for(collecte, timeout=5)

    asyncio.run(scenario())
    assert jetons == ["jeton"]
    assert caplog.text.count("retro.connexion") == 1  # signalé une fois, pas à chaque essai


def collecter_un_cycle(tmp_path, monkeypatch, acces, pendant_l_attente=None):
    """Lance la collecte ; renvoie le compte à qui iraient les relevés, ou None si elle attend toujours."""
    coffre = Coffre(tmp_path / "secrets" / "renault.json", tmp_path / "cles")
    coffre.ecrire({"locale": "fr_FR", "login_token": "jeton"} | acces)
    monkeypatch.setattr(module, "DELAI_CONNEXION", 0.01)
    proprietaires = []

    async def scenario():
        arret = asyncio.Event()

        async def cycle(self, horloge):
            proprietaires.append(self.utilisateur)
            arret.set()

        monkeypatch.setattr(Collecteur, "cycle", cycle)
        collecte = asyncio.create_task(tourner(Reglages(base=tmp_path / "b.sqlite", coffre=coffre, intervalle=600), arret))
        await asyncio.sleep(0.1)
        if pendant_l_attente:
            assert not collecte.done()
            pendant_l_attente()
            await asyncio.sleep(0.1)
        arret.set()
        await asyncio.wait_for(collecte, timeout=5)

    asyncio.run(scenario())
    return proprietaires[0] if proprietaires else None


def test_releves_donnes_au_compte_de_l_acces(tmp_path, monkeypatch):
    ouvrir(tmp_path, "retro-un", "retro-deux").fermer()
    assert collecter_un_cycle(tmp_path, monkeypatch, {"compte": "retro-deux"}) == 2


def test_acces_d_un_compte_disparu_jamais_donne_a_un_autre(tmp_path, monkeypatch, caplog):
    # Base recréée ou compte supprimé : le compte suivant ne doit pas recevoir la voiture de l'ancien
    ouvrir(tmp_path, "retro-nouveau").fermer()
    assert collecter_un_cycle(tmp_path, monkeypatch, {"compte": "retro-ancien"}) is None
    assert "retro.connexion" in caplog.text


def test_acces_enregistre_avant_les_comptes_garde_son_proprietaire(tmp_path, monkeypatch, caplog):
    # Sans compte Rétro, rien n'est collecté : les relevés n'appartiendraient à personne
    creer = lambda: ouvrir(tmp_path, "retro-un").fermer()  # noqa: E731
    assert collecter_un_cycle(tmp_path, monkeypatch, {}, pendant_l_attente=creer) == 1
    assert "créez" in caplog.text
    coffre = Coffre(tmp_path / "secrets" / "renault.json", tmp_path / "cles")
    assert coffre.lire() == {"locale": "fr_FR", "login_token": "jeton", "compte": "retro-un"}


def test_proprietaire_impossible_a_noter_sans_arreter_la_collecte(tmp_path, monkeypatch, caplog):
    # Disque plein : le site s'arrête avec la collecte, et l'historique ne serait plus consultable (ENF-11)
    ouvrir(tmp_path, "retro-un").fermer()

    def plein(self, compte):
        raise OSError("disque plein")

    monkeypatch.setattr(Coffre, "attribuer", plein)
    assert collecter_un_cycle(tmp_path, monkeypatch, {}) == 1
    assert "disque plein" in caplog.text


def attendre_puis(tmp_path, monkeypatch, pendant_l_attente):
    """Lance la collecte avec ce qui est déjà enregistré ; renvoie le jeton utilisé, ou None si elle attend toujours."""
    coffre = Coffre(tmp_path / "secrets" / "renault.json", tmp_path / "cles")
    monkeypatch.setattr(module, "DELAI_CONNEXION", 0.01)
    jetons = []

    async def scenario():
        arret = asyncio.Event()

        async def cycle(self, horloge):
            jetons.append(self.client.session.login_token)
            arret.set()

        monkeypatch.setattr(Collecteur, "cycle", cycle)
        collecte = asyncio.create_task(tourner(Reglages(base=tmp_path / "b.sqlite", coffre=coffre, intervalle=600), arret))
        await asyncio.sleep(0.1)
        assert not collecte.done()
        pendant_l_attente(coffre)
        await asyncio.sleep(0.1)
        arret.set()
        await asyncio.wait_for(collecte, timeout=5)

    asyncio.run(scenario())
    return jetons[0] if jetons else None


def test_acces_en_clair_chiffre_des_le_demarrage(tmp_path, monkeypatch):
    # Même sans compte Rétro : le jeton ne reste pas lisible en attendant
    chemin = tmp_path / "secrets" / "renault.json"
    chemin.parent.mkdir()
    chemin.touch(0o600)
    chemin.write_text('{"locale": "fr_FR", "login_token": "jeton-secret"}')

    def verifier(coffre):
        assert "jeton-secret" not in chemin.read_text()
        ouvrir(tmp_path, "retro-un").fermer()

    assert attendre_puis(tmp_path, monkeypatch, verifier) == "jeton-secret"


def test_site_disponible_pendant_que_l_acces_est_chiffre(tmp_path, monkeypatch):
    # Sur Mac, exclure la clé des sauvegardes peut prendre dix secondes, et la collecte tourne avec le site
    ouvrir(tmp_path, "retro-un").fermer()
    coffre = Coffre(tmp_path / "secrets" / "renault.json", tmp_path / "cles")
    coffre.ecrire({"locale": "fr_FR", "login_token": "jeton", "compte": "retro-un"})
    lire = Coffre.lire
    monkeypatch.setattr(Coffre, "lire", lambda self: (time.sleep(0.5), lire(self))[1])

    async def scenario():
        arret = asyncio.Event()

        async def cycle(self, horloge):
            arret.set()

        monkeypatch.setattr(Collecteur, "cycle", cycle)
        collecte = asyncio.create_task(tourner(Reglages(base=tmp_path / "b.sqlite", coffre=coffre, intervalle=600), arret))
        attentes = []
        while not collecte.done():
            debut = time.monotonic()
            await asyncio.sleep(0.01)
            attentes.append(time.monotonic() - debut)
        await collecte
        return max(attentes)

    assert asyncio.run(scenario()) < 0.25


def test_cle_perdue_rien_n_est_collecte_ni_ecrit_en_clair(tmp_path, monkeypatch, caplog):
    ouvrir(tmp_path, "retro-un").fermer()
    coffre = Coffre(tmp_path / "secrets" / "renault.json", tmp_path / "cles")
    coffre.ecrire({"locale": "fr_FR", "login_token": "jeton-secret", "compte": "retro-un"})
    avant = coffre.chemin.read_text()
    coffre.cles.rename(tmp_path / "rangees")

    def remettre(coffre):
        assert coffre.chemin.read_text() == avant and not coffre.cles.exists()
        assert caplog.text.count("introuvable") == 1 and "retro.connexion" in caplog.text
        (tmp_path / "rangees").rename(coffre.cles)

    assert attendre_puis(tmp_path, monkeypatch, remettre) == "jeton-secret"


@pytest.mark.parametrize("panne", [NotAuthenticatedException, RenaultException, aiohttp.ClientError, ValueError])
def test_jeton_absent_du_journal(tmp_path, monkeypatch, caplog, panne):
    # Une bibliothèque peut mettre dans son erreur l'adresse ou le contenu d'une requête
    caplog.set_level("DEBUG")
    ouvrir(tmp_path, "retro-un").fermer()
    coffre = Coffre(tmp_path / "secrets" / "renault.json", tmp_path / "cles")
    coffre.ecrire({"locale": "fr_FR", "login_token": "jeton-secret", "device_ids": {"gmid": "appareil-secret"}, "compte": "retro-un"})
    appels = []

    async def scenario():
        arret = asyncio.Event()

        async def comptes(self):
            appels.append(self.session.login_token)
            if len(appels) == 2:
                arret.set()
            raise panne(f"login_token={self.session.login_token}&gmid={self.session.device_ids['gmid']}")

        monkeypatch.setattr(module.RenaultClient, "get_api_accounts", comptes)
        monkeypatch.setattr(module, "DELAI_ACCES_REFUSE", 0)
        await asyncio.wait_for(tourner(Reglages(base=tmp_path / "b.sqlite", coffre=coffre, intervalle=0), arret), timeout=5)

    asyncio.run(scenario())
    assert appels == ["jeton-secret"] * 2 and caplog.records
    (cle,) = (f.read_text() for f in coffre.cles.iterdir())
    assert not any(secret in caplog.text for secret in ("jeton-secret", "appareil-secret", cle))


def test_base_illisible_pendant_l_attente_sans_arreter_la_collecte(tmp_path, monkeypatch, caplog):
    ouvrir(tmp_path, "retro-un").fermer()
    lire, pannes = Base.utilisateurs, [sqlite3.OperationalError("disk I/O error")]
    monkeypatch.setattr(Base, "utilisateurs", lambda self: lire(self) if not pannes else (_ for _ in ()).throw(pannes.pop()))
    assert collecter_un_cycle(tmp_path, monkeypatch, {"compte": "retro-un"}) == 1
    assert "disk I/O error" in caplog.text


def test_acces_sans_proprietaire_avec_plusieurs_comptes_refuse(tmp_path, monkeypatch, caplog):
    ouvrir(tmp_path, "retro-un", "retro-deux").fermer()
    assert collecter_un_cycle(tmp_path, monkeypatch, {}) is None
    assert "retro.connexion" in caplog.text


def test_acces_supprime_pendant_la_collecte_attend_une_nouvelle_connexion(tmp_path, monkeypatch):
    ouvrir(tmp_path).fermer()
    coffre = Coffre(tmp_path / "secrets" / "renault.json", tmp_path / "cles")
    coffre.ecrire({"locale": "fr_FR", "login_token": "ancien"})
    monkeypatch.setattr(module, "DELAI_ACCES_REFUSE", 0)
    monkeypatch.setattr(module, "DELAI_CONNEXION", 0.01)

    async def scenario():
        arret = asyncio.Event()

        async def cycle(self, horloge):
            coffre.chemin.unlink()
            raise AccesExpire

        monkeypatch.setattr(Collecteur, "cycle", cycle)
        reglages = Reglages(base=tmp_path / "b.sqlite", coffre=coffre, intervalle=600)
        collecte = asyncio.create_task(tourner(reglages, arret))
        await asyncio.sleep(0.2)
        assert not collecte.done()
        arret.set()
        await asyncio.wait_for(collecte, timeout=5)

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "panne", [ValueError("réponse incomplète"), sqlite3.OperationalError("disque plein")], ids=lambda exc: type(exc).__name__
)
def test_erreur_imprevue_sans_arreter_la_collecte(tmp_path, monkeypatch, caplog, panne):
    # Le site s'arrête avec la collecte : une panne de Renault ne doit pas fermer l'historique (ENF-11)
    ouvrir(tmp_path).fermer()
    coffre = Coffre(tmp_path / "secrets" / "renault.json", tmp_path / "cles")
    coffre.ecrire({"locale": "fr_FR", "login_token": "jeton"})
    cycles = []

    async def scenario():
        arret = asyncio.Event()

        async def cycle(self, horloge):
            cycles.append(horloge)
            if len(cycles) == 1:
                raise panne
            arret.set()

        monkeypatch.setattr(Collecteur, "cycle", cycle)
        reglages = Reglages(base=tmp_path / "b.sqlite", coffre=coffre, intervalle=0)
        await asyncio.wait_for(tourner(reglages, arret), timeout=5)

    asyncio.run(scenario())
    assert len(cycles) == 2 and type(panne).__name__ in caplog.text


def test_acces_expire_pendant_la_liste_signale(tmp_path):
    class CompteExpire:
        async def get_api_vehicles(self):
            raise NotAuthenticatedException("Authentication expired.")

    class ClientExpire:
        async def get_api_accounts(self):
            return [CompteExpire()]

    with pytest.raises(AccesExpire):
        asyncio.run(Collecteur(ClientExpire(), ouvrir(tmp_path), 1).cycle(0))
