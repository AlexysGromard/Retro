"""Appel de phares et klaxon, du site jusqu'à un faux Renault. Aucune vraie voiture n'est appelée (conftest.py)."""

import asyncio
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import aiohttp
import pytest
from faux_renault import MOT_DE_PASSE, personne, voiture
from renault_api.exceptions import EndpointNotAvailableError, NotAuthenticatedException
from renault_api.kamereon import exceptions as kamereon

from retro import collecteur, commandes
from retro.base import Base
from retro.coffre import Coffre
from retro.comptes import Comptes
from retro.reglages import Reglages

VIN = "VF1ATEST000001234"


@pytest.fixture
def reglages(tmp_path, monkeypatch):
    for nom, valeur in (("DELAI_BASE", 0.02), ("DELAI_COMMANDES", 0.02), ("DECALAGE", 0)):
        monkeypatch.setattr(collecteur, nom, valeur)
    Base(tmp_path / "b.sqlite").fermer()
    Coffre(tmp_path / "b.sqlite", tmp_path / "cles").preparer()
    return Reglages(base=tmp_path / "b.sqlite", cles=tmp_path / "cles", intervalle=600)


@pytest.fixture
def site(reglages, connecte, renault):
    """Compte connecté à My Renault, avec une voiture suivie."""
    with connecte(reglages.base) as navigateur:
        associer(navigateur, renault, reglages)
        yield navigateur


def associer(navigateur, renault, reglages, identifiant="alice@exemple.fr", modele=None):
    renault.comptes[identifiant] = personne(voiture(VIN))
    assert navigateur.post("/api/renault/connexion", json={"identifiant": identifiant, "motDePasse": MOT_DE_PASSE}).status_code == 200
    base = Base(reglages.base)
    compte = base.utilisateurs()[navigateur.get("/api/compte").json()["identifiant"]]
    navigateur.voiture = base.vehicule(compte, VIN, "Clio", modele, None, "2026-12-01T08:00:00+00:00")
    base.fermer()


def executer(reglages, requete, *valeurs):
    with closing(sqlite3.connect(reglages.base, timeout=5)) as cnx, cnx:
        return cnx.execute(requete, valeurs).fetchall()


def commander(site, commande="phares"):
    return site.post(f"/api/vehicules/{site.voiture}/commandes", json={"commande": commande})


def etat(site):
    return site.get(f"/api/vehicules/{site.voiture}/commandes").json()


def resultat(site):
    return etat(site)["derniere"]["resultat"]


def collecter(reglages, *etapes):
    """Lance la collecte. Chaque étape est une action, ou une condition à attendre."""

    async def scenario():
        arret = asyncio.Event()
        collecte = asyncio.create_task(collecteur.tourner(reglages, arret))
        try:
            for etape in etapes:
                fin = time.monotonic() + 5
                while (await asyncio.to_thread(etape)) is False:
                    assert not collecte.done() and time.monotonic() < fin, "rien ne s'est passé"
                    await asyncio.sleep(0.02)
        finally:
            arret.set()
            await asyncio.wait_for(collecte, timeout=5)

    asyncio.run(scenario())


def prete(reglages):
    """Le collecteur connaît la voiture."""
    return lambda: executer(reglages, "SELECT COUNT(*) FROM connexions_renault WHERE listee_le IS NOT NULL") == [(1,)]


@pytest.mark.parametrize(("commande", "cible"), [("phares", "lights"), ("klaxon", "horn")])
def test_commande_envoyee_une_fois(reglages, site, renault, commande, cible):
    collecter(
        reglages, prete(reglages),
        lambda: commander(site, commande).status_code == 202,
        lambda: resultat(site) == "envoyee",
        lambda: time.sleep(0.2),
    )
    assert renault.commandes == [(VIN, cible)]
    derniere = etat(site)["derniere"]
    assert (derniere["commande"], derniere["numero"]) == (commande, 1)
    ((demandee_le,),) = executer(reglages, "SELECT demandee_le FROM commandes")
    assert abs(demandee_le - time.time()) < 10


def test_commande_inconnue_refusee(site, reglages):
    assert [commander(site, c).status_code for c in ("portes", "actions/hvac-start", "", None)] == [422] * 4
    assert executer(reglages, "SELECT * FROM commandes") == []


def test_une_par_minute(site, avancer):
    assert commander(site).status_code == 202
    refus = commander(site, "klaxon")
    assert refus.status_code == 429 and "Attendez" in refus.json()["detail"]
    assert 58 <= etat(site)["attente"] <= 60


def test_nouvelle_commande_apres_une_minute(reglages, site, avancer):
    commander(site)
    executer(reglages, "UPDATE commandes SET resultat = 'envoyee'")
    avancer(58)
    assert commander(site).status_code == 429
    avancer(3)
    assert etat(site)["attente"] == 0 and commander(site).status_code == 202


def test_deux_demandes_en_meme_temps(reglages, site):
    with ThreadPoolExecutor(8) as fils:
        statuts = list(fils.map(lambda _: commander(site).status_code, range(8)))
    assert sorted(statuts) == [202] + [429] * 7


def test_limite_partagee_entre_deux_comptes(reglages, site, renault, connecte):
    """La même voiture, suivie par deux comptes Rétro."""
    with connecte(reglages.base) as autre:
        associer(autre, renault, reglages, "bob@exemple.fr")
        assert autre.voiture != site.voiture
        assert commander(site).status_code == 202 and commander(autre).status_code == 429
        assert etat(autre)["derniere"] is None  # sans dire ce que l'autre a envoyé


def test_demande_perimee_jamais_envoyee(reglages, site, renault, avancer):
    """Rétro était arrêté : la voiture ne doit pas klaxonner à son redémarrage."""
    commander(site, "klaxon")
    assert resultat(site) == "en_attente"
    avancer(commandes.DUREE_DEMANDE + 1)
    assert resultat(site) == "non_envoyee" and etat(site)["attente"] == 0
    collecter(reglages, prete(reglages), lambda: time.sleep(0.2))
    assert renault.commandes == []
    # Rien n'est parti : on peut redemander aussitôt, et seule la nouvelle demande est envoyée
    assert commander(site).status_code == 202
    collecter(reglages, lambda: resultat(site) == "envoyee")
    assert renault.commandes == [(VIN, "lights")]


def test_jamais_renvoyee_si_la_reponse_se_perd(reglages, site, renault):
    renault.muet = True
    collecter(
        reglages, prete(reglages), lambda: commander(site).status_code == 202,
        lambda: resultat(site) == "sans_reponse", lambda: time.sleep(0.2),
    )
    assert renault.commandes == [(VIN, "lights")]
    assert commander(site).status_code == 429  # la voiture l'a peut-être reçue


def test_renault_trop_lent(reglages, site, renault, monkeypatch):
    monkeypatch.setattr(commandes, "DELAI_RENAULT", 0.1)
    collecter(
        reglages, prete(reglages), lambda: setattr(renault, "lent", 0.5), lambda: commander(site).status_code == 202,
        lambda: resultat(site) == "sans_reponse",
    )


def test_arret_pendant_l_envoi(reglages, site, renault, avancer):
    """Au redémarrage, personne ne sait si la voiture l'a reçue : elle n'est pas renvoyée."""
    collecter(
        reglages, prete(reglages), lambda: setattr(renault, "lent", 1), lambda: commander(site).status_code == 202,
        lambda: executer(reglages, "SELECT resultat FROM commandes") == [("en_cours",)],
    )
    assert resultat(site) == "en_attente"
    renault.lent = 0
    time.sleep(1.1)
    recues = len(renault.commandes)
    collecter(reglages, prete(reglages), lambda: time.sleep(0.2))
    assert len(renault.commandes) == recues <= 1
    avancer(commandes.DUREE_DEMANDE + commandes.DELAI_RENAULT + 6)
    assert resultat(site) == "sans_reponse" and etat(site)["attente"] > 0


def test_commande_que_la_voiture_n_accepte_pas(reglages, site, renault, avancer):
    renault.refus["horn-lights"] = "err.func.wired.forbidden"
    collecter(
        reglages, prete(reglages), lambda: commander(site, "klaxon").status_code == 202,
        lambda: resultat(site) == "indisponible",
    )
    assert etat(site)["possibles"] == ["phares"]
    avancer(61)
    assert commander(site, "klaxon").status_code == 409
    executer(reglages, "UPDATE commandes SET demandee_le = demandee_le - ?", commandes.DUREE_REFUS)
    assert etat(site)["possibles"] == ["phares", "klaxon"]  # un service a pu être activé


@pytest.mark.parametrize(("modele", "possibles"), [
    (None, ["phares", "klaxon"]), ("INCONNU", ["phares", "klaxon"]), ("R5E1VE", ["phares", "klaxon"]), ("XJA1VP", []),
])
def test_modeles_qui_refusent_les_commandes(reglages, site, modele, possibles):
    executer(reglages, "UPDATE vehicules SET code_modele = ?", modele)
    assert etat(site)["possibles"] == possibles
    assert commander(site).status_code == (202 if possibles else 409)


@pytest.mark.parametrize("requete", [
    "UPDATE vehicules SET suivi = 0", "UPDATE vehicules SET suivi = NULL", "UPDATE vehicules SET presente = 0",
    "UPDATE connexions_renault SET statut = 'a_valider'", "UPDATE connexions_renault SET acces = NULL", "DELETE FROM connexions_renault",
])
def test_voiture_que_retro_ne_peut_pas_joindre(reglages, site, requete):
    executer(reglages, requete)
    assert etat(site)["possibles"] == [] and commander(site).status_code == 409


def test_voiture_decochee_juste_apres_la_demande(reglages, site, renault):
    commander(site)
    executer(reglages, "UPDATE vehicules SET suivi = 0")
    collecter(reglages, prete(reglages), lambda: time.sleep(0.2))
    assert renault.commandes == []


@pytest.mark.parametrize(("erreur", "attendu"), [
    (kamereon.ForbiddenException("x", "x"), "indisponible"),
    (kamereon.NotSupportedException("x", "x"), "indisponible"),
    (EndpointNotAvailableError("x", "x"), "indisponible"),
    (kamereon.QuotaLimitException("x", "x"), "refusee"),
    (kamereon.PrivacyModeOnException("x", "x"), "refusee"),
    (NotAuthenticatedException("x"), "non_envoyee"),
    (aiohttp.ClientConnectorError(None, OSError()), "non_envoyee"),
    # Peut arriver entre Renault et la voiture, après l'envoi
    (kamereon.InvalidUpstreamException("x", "x"), "sans_reponse"),
    (kamereon.FailedForwardException("x", "x"), "sans_reponse"),
    (kamereon.KamereonResponseException("x", "x"), "sans_reponse"),
    (aiohttp.ServerDisconnectedError(), "sans_reponse"),
    (TimeoutError(), "sans_reponse"),
    (ValueError("x"), "sans_reponse"),
])
def test_ce_que_dit_une_erreur(erreur, attendu):
    assert collecteur.resultat_apres(erreur) == attendu


def test_base_occupee_au_moment_de_l_envoi(reglages, site, renault, monkeypatch):
    """Sans pouvoir noter que la commande part, le collecteur ne l'envoie pas : il pourrait sinon l'envoyer deux fois."""
    prendre, pannes = commandes.prendre, [sqlite3.OperationalError("database is locked")]

    def bancal(*arguments):
        if pannes:
            assert renault.commandes == []
            raise pannes.pop()
        return prendre(*arguments)

    monkeypatch.setattr(commandes, "prendre", bancal)
    collecter(reglages, prete(reglages), lambda: commander(site).status_code == 202, lambda: resultat(site) == "envoyee")
    assert renault.commandes == [(VIN, "lights")] and not pannes


def test_commande_pendant_une_pause_des_releves(reglages, site, renault):
    """Après une panne, les relevés attendent jusqu'à une heure. Les commandes, elles, partent."""
    collecter(
        reglages, prete(reglages),
        lambda: renault.refus.update({"cockpit": "err.func.wired.overloaded"}),
        lambda: commander(site).status_code == 202, lambda: resultat(site) == "envoyee",
    )


def test_effacees_avec_les_trajets(reglages, site, avancer):
    commander(site)
    avancer(366 * 24 * 3600)
    Comptes(reglages.base, "http://localhost:8000").effacer_perime()
    assert executer(reglages, "SELECT * FROM commandes") == []


def test_rien_dans_le_journal_sur_les_commandes_reussies(reglages, site, caplog):
    """Le journal ne s'efface pas avec les trajets : il dirait quand la personne était près de sa voiture."""
    caplog.set_level("INFO")
    collecter(reglages, prete(reglages), lambda: commander(site).status_code == 202, lambda: resultat(site) == "envoyee")
    assert not [m for m in caplog.messages if ("phares" in m or "commande" in m) and "http" not in m]  # http : client de test
