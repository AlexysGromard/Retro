import asyncio
import sqlite3
import time
from types import SimpleNamespace

import aiohttp
import pytest
from faux_renault import personne, voiture
from marshmallow import ValidationError
from proprietaire import Proprietaire
from renault_api.exceptions import NotAuthenticatedException, RenaultException
from renault_api.gigya.exceptions import GigyaResponseException
from renault_api.kamereon.exceptions import (
    FailedForwardException,
    KamereonResponseException,
    QuotaLimitException,
    ResourceNotFoundException,
)

from retro import collecteur as module
from retro import image
from retro.base import Base
from retro.coffre import Coffre, chiffrer, nommer
from retro.collecteur import DELAI_LISTE, Collecteur, tourner
from retro.image import ImageRefusee
from retro.reglages import Reglages

MOI = Proprietaire()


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


ENREGISTRER = Collecteur.enregistrer_vehicule  # remplacée dans les premiers tests


@pytest.fixture(autouse=True)
def voitures_choisies(monkeypatch, request):
    """Dans ces premiers tests, toute voiture trouvée est suivie, et ce qu'elle transmet est déjà connu."""
    if "renault" not in request.fixturenames:
        enregistrer = Collecteur.enregistrer_vehicule

        def choisir(self, vehicule, details, suivi=True):
            numero = enregistrer(self, vehicule, details, True)
            if self.base.vehicules(self.utilisateur)[vehicule.vin][2] is None:
                self.base.noter_transmet(numero, True)
            return numero

        monkeypatch.setattr(Collecteur, "enregistrer_vehicule", choisir)


def ouvrir(tmp_path, *identifiants):
    """Base avec un compte Rétro, numéro 1, ou avec ceux qui sont indiqués."""
    base = Base(tmp_path / "b.sqlite")
    with base.cnx:
        base.cnx.executemany(
            "INSERT INTO utilisateurs (identifiant, identifiant_passkey, cree_le, cle_positions) VALUES (?, ?, 't0', ?)",
            [(i, i.encode(), MOI.publique) for i in identifiants or ["retro-abc234"]],
        )
        if not identifiants:  # connexion des premiers tests, numéro 0
            base.cnx.execute(
                "INSERT INTO connexions_renault (id, utilisateur_id, cle, acces, connectee_le) VALUES (0, 1, '', NULL, 't0')"
            )
    return base


def releves(base):
    """Kilométrage, latitude et autonomie de chaque relevé."""
    lignes = base.cnx.execute("SELECT vehicule_id, kilometrage, position, autonomie FROM releves")
    return [(km, position and MOI.ouvrir(voiture, position)[0], autonomie) for voiture, km, position, autonomie in lignes]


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
    with pytest.raises((GigyaResponseException, NotAuthenticatedException)):
        asyncio.run(Collecteur(client, ouvrir(tmp_path), 1).cycle(0))


def test_autre_erreur_renault_remontee(tmp_path):
    client = FauxClient([], erreur=RenaultException("panne"))
    with pytest.raises(RenaultException):
        asyncio.run(Collecteur(client, ouvrir(tmp_path), 1).cycle(0))


@pytest.mark.parametrize(
    "panne",
    [
        FailedForwardException("err.tech.wired.kamereon-proxy", "panne"),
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
    with pytest.raises((GigyaResponseException, NotAuthenticatedException)):
        asyncio.run(collecteur.cycle(600))
    clio.panne = None
    asyncio.run(collecteur.cycle(4200))
    assert clio.appels == 3


def test_quota_depasse_arrete_les_appels_du_compte(tmp_path):
    base = ouvrir(tmp_path)
    clio, autre = FauxVehicule("VF1ATEST000001234", COCKPIT, POSITION), FauxVehicule("VF1CTEST000005678", COCKPIT, POSITION)
    collecteur = Collecteur(FauxClient([clio, autre]), base, 1)
    clio.panne = QuotaLimitException("err.func.wired.overloaded", "quota")
    with pytest.raises(QuotaLimitException):
        asyncio.run(collecteur.cycle(0))
    assert (clio.appels, autre.appels) == (1, 0)


def test_compte_avec_beaucoup_de_voitures_releve_moins_souvent(tmp_path):
    vehicules = [FauxVehicule(f"VF1A{i}", COCKPIT, POSITION) for i in range(10)]
    collecteur = Collecteur(FauxClient(vehicules), ouvrir(tmp_path), 1)
    for horloge in range(0, 3600, 5):
        asyncio.run(collecteur.cycle(horloge))
    assert sum(v.appels for v in vehicules) * module.APPELS_PAR_RELEVE <= module.APPELS_PAR_HEURE


def test_voiture_de_plusieurs_comptes_pas_relevee_plus_souvent(tmp_path):
    base = ouvrir(tmp_path, "retro-un", "retro-deux", "retro-trois")
    with base.cnx:
        base.cnx.executemany(
            "INSERT INTO connexions_renault (id, utilisateur_id, cle, acces, connectee_le) VALUES (?, ?, '', x'00', 't0')",
            [(n, n) for n in (1, 2, 3)],
        )
    tours, clio, lectures = module.Tours(), FauxVehicule("VF1ATEST000001234", COCKPIT, POSITION), []
    collecteurs = {n: Collecteur(FauxClient([clio]), base, n, n, 600, tours) for n in (1, 2, 3)}

    def passer(debut, fin):
        lectures.clear()
        for horloge in range(debut, fin, 5):
            for n, collecteur in collecteurs.items():
                avant = clio.appels
                asyncio.run(collecteur.cycle(horloge))
                lectures.extend([(horloge, n)] * (clio.appels - avant))
        dates = [h for h, _ in lectures]
        assert all(b - a >= 600 for a, b in zip(dates, dates[1:]))
        return [n for _, n in lectures]

    tour = passer(0, 6 * 3600)
    assert len(tour) >= 34  # presque autant que les 36 d'un seul compte
    assert all(11 <= tour.count(n) <= 13 for n in (1, 2, 3))  # chacun son tour
    # Un compte en panne, ou arrêté, laisse sa place
    for n in (2, 3):
        del collecteurs[n]
        tours.renoncer(n)
    assert len(passer(6 * 3600, 12 * 3600)) >= 35


def test_tour_garde_pendant_un_long_cycle():
    tours = module.Tours()
    assert tours.prendre("VF1A", 1, 0, 600)
    assert not tours.prendre("VF1A", 2, 5, 600)
    # Le compte 2 passe ensuite plus d'une minute à lire d'autres voitures : le compte 1 ne prend pas sa place
    assert not tours.prendre("VF1A", 1, 600, 600)
    assert tours.prendre("VF1A", 2, 660, 600)
    # En panne ou arrêté, il ne fait plus attendre personne. S'il attend une autre voiture, seul ce tour est rendu.
    assert not tours.prendre("VF1A", 1, 1250, 600) and tours.prendre("VF1A", 1, 1260, 600)
    assert not tours.prendre("VF1A", 2, 1265, 600)
    tours.renoncer(2, sauf=["VF1B"])
    assert tours.prendre("VF1A", 1, 1860, 600)


def test_heure_du_releve_apres_une_voiture_lente(tmp_path):
    base, tours = ouvrir(tmp_path), module.Tours()
    lente, partagee = FauxVehicule("VF1ATEST000001234", COCKPIT, POSITION), FauxVehicule("VF1BTEST000004321", COCKPIT, POSITION)

    async def attendre():
        await asyncio.sleep(0.2)
        return POSITION

    lente.get_location = attendre
    asyncio.run(Collecteur(FauxClient([lente, partagee]), base, 1, 0, 600, tours).cycle(1000))
    assert tours.derniers[partagee.vin][1] >= 1000.2


def test_se_reconnecter_releve_aussitot(tmp_path):
    base, tours, clio = ouvrir(tmp_path), module.Tours(), FauxVehicule("VF1ATEST000001234", COCKPIT, POSITION)
    for _ in range(2):  # une reconnexion crée un nouveau collecteur
        asyncio.run(Collecteur(FauxClient([clio]), base, 1, 0, 600, tours).cycle(1000))
    assert clio.appels == 2


# Collecte complète, avec la vraie bibliothèque et un faux Renault


@pytest.fixture
def reglages(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "DELAI_BASE", 0.02)
    monkeypatch.setattr(module, "DECALAGE", 0)
    monkeypatch.setattr(module, "PREMIERE_PAUSE", 0.05)
    ouvrir(tmp_path, "retro-alice", "retro-bob").fermer()
    reglages = Reglages(base=tmp_path / "b.sqlite", cles=tmp_path / "cles", intervalle=600)
    reglages.coffre.preparer()
    return reglages


ALICE, BOB = 1, 2


def connecter(reglages, renault, utilisateur, identifiant):
    """Ce que fait le site après une connexion réussie. Renvoie le jeton."""
    compte = {ALICE: "retro-alice", BOB: "retro-bob"}[utilisateur]
    jeton = f"jeton-secret-{len(renault.jetons)}"
    renault.jetons[jeton] = identifiant
    base = Base(reglages.base)
    with base.cnx:
        ((cle,),) = base.cnx.execute("SELECT valeur FROM cle_publique")
        base.cnx.execute("DELETE FROM connexions_renault WHERE utilisateur_id = ?", (utilisateur,))
        base.cnx.execute(
            "INSERT INTO connexions_renault (utilisateur_id, cle, acces, connectee_le) VALUES (?, ?, ?, 't0')",
            (utilisateur, nommer(cle), chiffrer(cle, compte, {"locale": "fr_FR", "login_token": jeton})),
        )
    base.fermer()
    return jeton


def lire(reglages, requete, *valeurs):
    base = Base(reglages.base)
    with base.cnx:
        lignes = base.cnx.execute(requete, valeurs).fetchall()
    base.fermer()
    return lignes


def choisir(reglages, *vins):
    for vin in vins:
        lire(reglages, "UPDATE vehicules SET suivi = 1 WHERE vin = ?", vin)


def kilometrages(reglages, utilisateur):
    return [k for k, in lire(
        reglages, "SELECT kilometrage FROM releves JOIN vehicules ON vehicules.id = vehicule_id WHERE utilisateur_id = ?", utilisateur
    )]


def collecter(reglages, *etapes):
    """Lance la collecte. Chaque étape est une action, ou une condition à attendre."""

    async def scenario():
        arret = asyncio.Event()
        collecte = asyncio.create_task(tourner(reglages, arret))
        try:
            for etape in etapes:
                fin = time.monotonic() + 5
                while (resultat := etape()) is False:
                    assert not collecte.done() and time.monotonic() < fin, "rien ne s'est passé"
                    await asyncio.sleep(0.02)
                assert resultat is None or resultat is True
        finally:
            arret.set()
            await asyncio.wait_for(collecte, timeout=5)

    asyncio.run(scenario())


def listees(reglages, nombre):
    return lambda: lire(reglages, "SELECT COUNT(*) FROM connexions_renault WHERE listee_le IS NOT NULL") == [(nombre,)]


def statut(reglages, utilisateur):
    return lire(reglages, "SELECT statut, acces IS NOT NULL FROM connexions_renault WHERE utilisateur_id = ?", utilisateur)[0]


def test_deux_comptes_releves_chacun_pour_soi(reglages, renault):
    renault.comptes |= {"alice": personne(voiture("VF1A")), "bob": personne(voiture("VF1B", "Zoé"))}
    renault.comptes["bob"].voitures["VF1B"]["cockpit"] = {"totalMileage": 42}
    collecter(
        reglages,
        lambda: connecter(reglages, renault, ALICE, "alice") and None,
        lambda: connecter(reglages, renault, BOB, "bob") and None,
        listees(reglages, 2),
        lambda: choisir(reglages, "VF1A", "VF1B"),
        lambda: kilometrages(reglages, ALICE) == [5689] and kilometrages(reglages, BOB) == [42],
    )


@pytest.mark.parametrize("panne", ["session fermée", "quota", "Gigya", "réponse illisible"])
def test_un_compte_en_erreur_ne_bloque_pas_l_autre(reglages, renault, panne):
    renault.comptes |= {"alice": personne(voiture("VF1A")), "bob": personne(voiture("VF1B"))}
    connecter(reglages, renault, ALICE, "alice")
    connecter(reglages, renault, BOB, "bob")
    renault.refus |= {
        "session fermée": {("accounts.getAccountInfo", "alice"): 403005},
        "quota": {("alice", "alice"): "err.func.wired.overloaded"},
        "Gigya": {("accounts.getAccountInfo", "alice"): 500001},
        "réponse illisible": {("alice", "alice"): 12},
    }[panne]
    collecter(
        reglages, listees(reglages, 1), lambda: choisir(reglages, "VF1B"), lambda: kilometrages(reglages, BOB) == [5689]
    )
    assert kilometrages(reglages, ALICE) == []


def test_deux_comptes_avec_la_meme_voiture_ne_la_relevent_pas_ensemble(reglages, renault):
    renault.comptes["alice"] = renault.comptes["bob"] = personne(voiture("VF1A"))
    connecter(reglages, renault, ALICE, "alice")
    connecter(reglages, renault, BOB, "bob")
    collecter(
        reglages, listees(reglages, 2), lambda: choisir(reglages, "VF1A"),
        lambda: bool(kilometrages(reglages, ALICE) or kilometrages(reglages, BOB)), lambda: time.sleep(0.2),
    )
    assert sorted([kilometrages(reglages, ALICE), kilometrages(reglages, BOB)]) == [[], [5689]]


def test_rien_n_est_releve_avant_le_choix(reglages, renault):
    renault.comptes["alice"] = personne(voiture("VF1A"), voiture("VF1B", "Twingo", transmet=False), voiture("VF1C"))
    connecter(reglages, renault, ALICE, "alice")
    collecter(
        reglages, listees(reglages, 1),
        lambda: time.sleep(0.2),
        lambda: kilometrages(reglages, ALICE) == [],
        lambda: choisir(reglages, "VF1A"),
        lambda: kilometrages(reglages, ALICE) == [5689],
    )
    assert lire(reglages, "SELECT vin, suivi, transmet FROM vehicules ORDER BY vin") == [("VF1A", 1, 1), ("VF1B", None, 0), ("VF1C", None, 1)]
    assert renault.appels["cockpit", "VF1C"] == 1  # l'essai seulement


def test_cocher_et_decocher_ne_sollicite_pas_renault(reglages, renault):
    renault.comptes["alice"] = personne(voiture("VF1A"))
    connecter(reglages, renault, ALICE, "alice")
    bascules = [
        lambda: (lire(reglages, "UPDATE vehicules SET suivi = 1 - suivi"), time.sleep(0.05)) and None for _ in range(8)
    ]
    collecter(
        reglages, listees(reglages, 1), lambda: choisir(reglages, "VF1A"), lambda: kilometrages(reglages, ALICE) == [5689], *bascules
    )
    assert renault.appels["cockpit", "VF1A"] == 2  # l'essai puis le relevé


def test_acces_ferme_par_renault_efface_puis_reconnexion(reglages, renault):
    renault.comptes["alice"] = personne(voiture("VF1A"))
    jeton = connecter(reglages, renault, ALICE, "alice")
    appels = []
    collecter(
        reglages, listees(reglages, 1), lambda: choisir(reglages, "VF1A"), lambda: kilometrages(reglages, ALICE) == [5689],
        lambda: renault.jetons.pop(jeton) and None,
        lambda: connecter(reglages, renault, ALICE, "inconnu") and renault.jetons.popitem() and None,
        lambda: statut(reglages, ALICE) == ("a_reconnecter", 0),
        lambda: appels.append(renault.appels.total()),
        lambda: time.sleep(0.2),
        lambda: appels == [renault.appels.total()],  # plus aucun appel avec un accès refusé
        lambda: renault.comptes["alice"].voitures["VF1A"].update(cockpit={"totalMileage": 6000}),
        lambda: connecter(reglages, renault, ALICE, "alice") and None,
        lambda: kilometrages(reglages, ALICE) == [5689, 6000],  # même voiture, historique gardé, choix gardé
    )
    assert statut(reglages, ALICE) == ("active", 1)


def test_panne_de_gigya_ne_demande_pas_de_se_reconnecter(reglages, renault):
    # Tout le monde ressaisirait son mot de passe en même temps
    renault.comptes["alice"] = personne(voiture("VF1A"))
    connecter(reglages, renault, ALICE, "alice")
    renault.refus["accounts.getAccountInfo"] = renault.refus["accounts.getJWT"] = 403048
    collecter(
        reglages,
        lambda: renault.appels.total() >= 3,
        lambda: statut(reglages, ALICE) == ("active", 1),
        lambda: renault.refus.clear(),
        listees(reglages, 1),
    )


def test_compte_a_valider_chez_renault_signale_puis_repris(reglages, renault, monkeypatch):
    monkeypatch.setattr(module, "PAUSE_MAXIMALE", 0.05)
    renault.comptes["alice"] = personne(voiture("VF1A"))
    connecter(reglages, renault, ALICE, "alice")
    renault.refus["accounts.getAccountInfo"] = 403100
    collecter(
        reglages,
        lambda: statut(reglages, ALICE) == ("a_valider", 1),
        lambda: renault.refus.clear(),
        lambda: statut(reglages, ALICE) == ("active", 1),
    )


def test_attente_qui_double_apres_chaque_refus(tmp_path, monkeypatch):
    pauses = []

    async def attendre(self, duree):
        pauses.append(duree)
        if len(pauses) == 8:
            raise asyncio.CancelledError

    monkeypatch.setattr(Collecteur, "attendre", attendre)
    client = FauxClient([], erreur=RenaultException("panne"))
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(Collecteur(client, ouvrir(tmp_path), 1).tourner())
    assert pauses == [60, 120, 240, 480, 960, 1920, 3600, 3600]


def test_comptes_decales_et_acces_remplace_arrete(reglages, renault, monkeypatch):
    lances = []

    async def suivre(base, utilisateur, connexion, acces, intervalle, decalage, tours):
        lances.append((utilisateur, decalage))
        await asyncio.Event().wait()

    monkeypatch.setattr(module, "suivre", suivre)
    connecter(reglages, renault, ALICE, "alice")
    connecter(reglages, renault, BOB, "bob")
    base = Base(reglages.base)

    async def scenario():
        collecte = module.Collecte(base, reglages.coffre, 600)
        await collecte.ajuster(30)
        ancienne = collecte.taches[1]
        await asyncio.sleep(0)
        connecter(reglages, renault, ALICE, "alice")
        await collecte.ajuster()
        await asyncio.sleep(0)
        assert ancienne.cancelled() and len(collecte.taches) == 2
        await collecte.arreter()

    asyncio.run(scenario())
    base.fermer()
    assert lances == [(ALICE, 0), (BOB, 30), (ALICE, 0)]


@pytest.mark.parametrize(
    "depart",
    [
        "UPDATE vehicules SET suivi = 0 WHERE utilisateur_id = 1",
        "DELETE FROM connexions_renault WHERE utilisateur_id = 1",
        "UPDATE connexions_renault SET acces = NULL WHERE utilisateur_id = 1",
        "DELETE FROM vehicules WHERE utilisateur_id = 1",
    ],
    ids=["voiture décochée", "accès retiré", "accès fermé par Renault", "compte supprimé"],
)
def test_derniere_position_oubliee_quand_la_voiture_n_est_plus_suivie(reglages, renault, monkeypatch, depart):
    monkeypatch.setattr(module, "suivre", lambda *_: asyncio.sleep(0))
    connecter(reglages, renault, ALICE, "alice")
    connecter(reglages, renault, BOB, "bob")
    base = Base(reglages.base)
    voitures = [base.vehicule(utilisateur, "VF1A", "Clio", None, None, "t0", True) for utilisateur in (ALICE, BOB)]
    base.vues = dict.fromkeys(voitures, (47.2, -1.5))
    tours = []

    async def scenario():
        collecte = module.Collecte(base, reglages.coffre, 600)
        await collecte.ajuster()
        assert set(base.vues) == set(voitures)
        collecte.tours.prendre("VF1A", ALICE, 0, 600)
        collecte.tours.prendre("VF1A", BOB, 600, 600)
        tours.append(collecte.tours)
        lire(reglages, depart)
        await collecte.ajuster()
        await collecte.arreter()

    asyncio.run(scenario())
    base.fermer()
    assert set(base.vues) == {voitures[1]}
    assert set(tours[0].passes) == {("VF1A", BOB)}


@pytest.mark.parametrize("erreur", [RenaultException("détails"), TimeoutError()], ids=["Renault", "réseau"])
def test_voiture_aux_details_illisibles_sans_bloquer_les_autres(tmp_path, erreur):
    base = ouvrir(tmp_path)
    ancienne = FauxVehicule("VF1BTEST000004321", COCKPIT, POSITION)

    async def panne():
        raise erreur

    ancienne.get_details = panne
    collecteur = Collecteur(FauxClient([ancienne, FauxVehicule("VF1ATEST000001234", COCKPIT, POSITION)]), base, 1)
    asyncio.run(collecteur.cycle(0))
    assert releves(base) == [(5689, 47.2, 176)]
    del ancienne.get_details
    asyncio.run(collecteur.cycle(module.PAUSE_MAXIMALE))  # sans attendre le lendemain
    assert len(releves(base)) == 2
    ancienne.get_details = panne
    with pytest.raises(type(erreur)):  # et non « aucune voiture »
        asyncio.run(Collecteur(FauxClient([ancienne]), ouvrir(tmp_path, "autre"), 2).cycle(0))


def test_panne_d_un_seul_des_comptes_de_la_personne(tmp_path):
    # Une personne peut avoir plusieurs comptes chez Renault : une voiture non listée n'est pas forcément partie
    base = ouvrir(tmp_path)
    base.vehicule(1, "VF1BTEST000004321", "Twingo", None, None, "t0")
    client = FauxClient([FauxVehicule("VF1ATEST000001234", COCKPIT, POSITION)])
    en_panne = FauxCompte([])

    async def panne():
        raise RenaultException("panne")

    async def comptes():
        return [FauxCompte(client.vehicules), en_panne]

    en_panne.get_api_vehicles, client.get_api_accounts = panne, comptes
    asyncio.run(Collecteur(client, base, 1).cycle(0))
    assert base.cnx.execute("SELECT presente FROM vehicules").fetchall() == [(1,), (1,)]
    base.noter_presence(1, set())
    asyncio.run(Collecteur(client, base, 1).cycle(0))
    assert base.cnx.execute("SELECT vin FROM vehicules WHERE presente").fetchall() == [("VF1ATEST000001234",)]


def test_quota_depasse_pendant_les_essais(tmp_path, monkeypatch):
    # Avec peu d'appels permis à chaque fois, la liste finit quand même par aboutir
    base = ouvrir(tmp_path)
    monkeypatch.setattr(Collecteur, "enregistrer_vehicule", ENREGISTRER)
    vehicules = [FauxVehicule(f"VF1A{i}") for i in range(5)]
    collecteur, restants = Collecteur(FauxClient(vehicules), base, 1), [0]

    def compter(lire):
        async def limite():
            restants[0] -= 1
            if restants[0] < 0:
                raise QuotaLimitException("err.func.wired.overloaded", "quota")
            return await lire()

        return limite

    for vehicule in vehicules:
        vehicule.get_cockpit = compter(vehicule.get_cockpit)
    for _ in range(2):
        restants[0] = 2
        with pytest.raises(QuotaLimitException):
            asyncio.run(collecteur.cycle(0))
    restants[0] = 2
    asyncio.run(collecteur.cycle(0))
    assert [v.appels for v in vehicules] == [1] * 5


def test_liste_en_panne_sans_arreter_les_releves(tmp_path):
    client = FauxClient([clio := FauxVehicule("VF1ATEST000001234", COCKPIT, POSITION)])
    collecteur = Collecteur(client, ouvrir(tmp_path), 1)
    asyncio.run(collecteur.cycle(0))
    client.erreur = RenaultException("panne")
    asyncio.run(collecteur.cycle(DELAI_LISTE))
    asyncio.run(collecteur.cycle(DELAI_LISTE + 600))
    assert clio.appels == 3
    client.erreur = None
    asyncio.run(collecteur.cycle(DELAI_LISTE + module.PAUSE_MAXIMALE))
    assert client.listes == 2


def test_voiture_decochee_pendant_son_releve(tmp_path):
    base = ouvrir(tmp_path)
    clio = FauxVehicule("VF1ATEST000001234", COCKPIT, POSITION)

    async def decocher():
        with base.cnx:
            base.cnx.execute("UPDATE vehicules SET suivi = 0")
        return POSITION

    clio.get_location = decocher
    asyncio.run(Collecteur(FauxClient([clio]), base, 1).cycle(0))
    assert releves(base) == []


def test_changer_de_compte_my_renault(reglages, renault):
    renault.comptes |= {"alice": personne(voiture("VF1A")), "alice2": personne(voiture("VF1B", "Zoé"))}
    connecter(reglages, renault, ALICE, "alice")
    presentes = lambda: lire(reglages, "SELECT vin, suivi FROM vehicules WHERE presente ORDER BY vin")  # noqa: E731
    collecter(
        reglages, listees(reglages, 1), lambda: presentes() == [("VF1A", None)], lambda: choisir(reglages, "VF1A"),
        lambda: kilometrages(reglages, ALICE) == [5689],
        lambda: connecter(reglages, renault, ALICE, "alice2") and None,
        listees(reglages, 1),
        lambda: presentes() == [("VF1B", None)],
        lambda: connecter(reglages, renault, ALICE, "alice") and None,
        listees(reglages, 1),
        lambda: presentes() == [("VF1A", 1)],  # de retour, avec le même choix
    )


def test_services_connectes_actives_plus_tard(reglages, renault):
    renault.comptes["alice"] = personne(voiture("VF1A", transmet=False))
    connecter(reglages, renault, ALICE, "alice")
    transmet = lambda: lire(reglages, "SELECT transmet FROM vehicules")  # noqa: E731
    collecter(
        reglages, listees(reglages, 1), lambda: transmet() == [(0,)],
        lambda: renault.comptes["alice"].voitures.update([voiture("VF1A")]),
        lambda: connecter(reglages, renault, ALICE, "alice") and None,
        lambda: transmet() == [(1,)],
    )


def test_cle_abimee_remplacee_pour_la_connexion_suivante(reglages, renault):
    renault.comptes["alice"] = personne(voiture("VF1A"))
    (fichier,) = reglages.cles.iterdir()
    connecter(reglages, renault, ALICE, "alice")
    fichier.write_text("")
    publiee = lire(reglages, "SELECT valeur FROM cle_publique")
    collecter(
        reglages, lambda: statut(reglages, ALICE) == ("a_reconnecter", 1),
        lambda: lire(reglages, "SELECT valeur FROM cle_publique") != publiee,
        lambda: connecter(reglages, renault, ALICE, "alice") and None,
        listees(reglages, 1),
    )


def test_cle_perdue_pendant_que_retro_tourne(reglages, renault, caplog):
    caplog.set_level("INFO")
    renault.comptes["alice"] = personne(voiture("VF1A"))
    collecter(
        reglages, lambda: "démarré" in caplog.text,
        lambda: [f.unlink() for f in reglages.cles.iterdir()] and None,
        lambda: connecter(reglages, renault, ALICE, "alice") and None,
        lambda: statut(reglages, ALICE) == ("a_reconnecter", 1),
        lambda: any(reglages.cles.iterdir()),
        lambda: connecter(reglages, renault, ALICE, "alice") and None,
        listees(reglages, 1),
    )


def test_acces_illisible_signale_meme_apres_une_panne_de_la_base(reglages, renault, monkeypatch):
    connecter(reglages, renault, ALICE, "alice")
    for fichier in reglages.cles.iterdir():
        fichier.unlink()
    noter, pannes = Base.noter_connexion, [sqlite3.OperationalError("disque plein")]

    def bancal(*arguments, **options):
        if pannes:
            raise pannes.pop()
        noter(*arguments, **options)

    monkeypatch.setattr(Base, "noter_connexion", bancal)
    collecter(reglages, lambda: statut(reglages, ALICE) == ("a_reconnecter", 1))


def test_positions_non_enregistrees_signalees(reglages, renault, caplog):
    renault.comptes |= {"alice": personne(voiture("VF1A")), "bob": personne(voiture("VF1B"))}
    connecter(reglages, renault, ALICE, "alice")
    connecter(reglages, renault, BOB, "bob")
    Base(reglages.base).cnx.execute("UPDATE utilisateurs SET cle_positions = NULL WHERE id = ?", (BOB,)).connection.commit()
    collecter(reglages, listees(reglages, 2))
    signales = [r.getMessage() for r in caplog.records if "positions non enregistrées" in r.getMessage()]
    assert len(signales) == 1 and signales[0].startswith(f"Compte {BOB} ")


def test_peu_de_voitures_essayees_a_la_fois(reglages, renault):
    renault.comptes["alice"] = personne(*(voiture(f"VF1A{i:02}") for i in range(module.ESSAIS_MAXIMUM + 3)))
    connecter(reglages, renault, ALICE, "alice")
    collecter(reglages, listees(reglages, 1))
    assert renault.appels["cockpit"] == module.ESSAIS_MAXIMUM


def test_panne_de_la_liste_jamais_prise_pour_un_compte_sans_voiture(reglages, renault):
    renault.comptes["alice"] = personne(voiture("VF1A"))
    connecter(reglages, renault, ALICE, "alice")
    renault.refus["vehicles"] = "err.tech.500"
    collecter(
        reglages,
        lambda: renault.appels["vehicles"] >= 2,
        lambda: lire(reglages, "SELECT listee_le FROM connexions_renault") == [(None,)],
        lambda: renault.refus.clear(),
        listees(reglages, 1),
    )


def test_compte_sans_voiture(reglages, renault):
    renault.comptes["alice"] = personne()
    connecter(reglages, renault, ALICE, "alice")
    collecter(reglages, listees(reglages, 1))
    assert lire(reglages, "SELECT * FROM vehicules") == []


def test_cle_absente_attendue_sans_rien_effacer(reglages, renault, tmp_path, caplog):
    renault.comptes["alice"] = personne(voiture("VF1A"))
    connecter(reglages, renault, ALICE, "alice")
    reglages.cles.rename(tmp_path / "rangees")

    def remettre():
        for fichier in (tmp_path / "rangees").iterdir():
            fichier.rename(reglages.cles / fichier.name)

    collecter(reglages, lambda: statut(reglages, ALICE) == ("a_reconnecter", 1), remettre, lambda: statut(reglages, ALICE) == ("active", 1))
    assert caplog.text.count("introuvable") == 1  # signalé une fois, pas à chaque essai


def test_changer_de_cle_pendant_la_collecte(reglages, renault):
    renault.comptes |= {"alice": personne(voiture("VF1A")), "bob": personne(voiture("VF1B"))}
    connecter(reglages, renault, ALICE, "alice")
    collecter(
        reglages, listees(reglages, 1),
        lambda: reglages.coffre.changer_cle() or None,
        lambda: connecter(reglages, renault, BOB, "bob") and None,
        listees(reglages, 2),
        lambda: statut(reglages, ALICE) == ("active", 1),
    )


def test_secrets_absents_du_journal(reglages, renault, caplog):
    caplog.set_level("DEBUG")
    renault.comptes["alice"] = personne(voiture("VF1ATEST000001234"))
    jeton = connecter(reglages, renault, ALICE, "alice")
    renault.refus["cockpit"] = renault.refus["location"] = "err.tech.500"
    collecter(reglages, listees(reglages, 1), lambda: choisir(reglages, "VF1ATEST000001234"), lambda: "aucune donnée" in caplog.text)
    ecrit = "\n".join(r.getMessage() for r in caplog.records if r.name.startswith("retro"))
    assert jeton not in ecrit and "VF1ATEST000001234" not in ecrit and "47.2" not in ecrit


def test_site_disponible_pendant_la_preparation_de_la_cle(reglages, monkeypatch):
    # Sur Mac, exclure la clé des sauvegardes peut prendre dix secondes, et la collecte tourne avec le site
    monkeypatch.setattr(Coffre, "preparer", lambda self: time.sleep(0.5))

    async def scenario():
        arret, attentes = asyncio.Event(), []
        collecte = asyncio.create_task(tourner(reglages, arret))
        for _ in range(30):
            debut = time.monotonic()
            await asyncio.sleep(0.01)
            attentes.append(time.monotonic() - debut)
        arret.set()
        await collecte
        return max(attentes)

    assert asyncio.run(scenario()) < 0.25


@pytest.mark.parametrize("ou", ["connexions", "vehicules", "noter_connexion"])
def test_base_en_panne_sans_arreter_la_collecte(reglages, renault, monkeypatch, ou):
    # Le site s'arrête avec la collecte : l'historique ne serait plus consultable (ENF-11)
    renault.comptes["alice"] = personne(voiture("VF1A"))
    connecter(reglages, renault, ALICE, "alice")
    vraie, pannes = getattr(Base, ou), [sqlite3.OperationalError("disk I/O error")] * 2
    monkeypatch.setattr(Base, ou, lambda self, *a, **k: vraie(self, *a, **k) if not pannes else (_ for _ in ()).throw(pannes.pop()))
    collecter(reglages, lambda: not pannes, listees(reglages, 1), lambda: statut(reglages, ALICE) == ("active", 1))


def test_acces_expire_pendant_la_liste_signale(tmp_path):
    class CompteExpire:
        async def get_api_vehicles(self):
            raise NotAuthenticatedException("Authentication expired.")

    class ClientExpire:
        async def get_api_accounts(self):
            return [CompteExpire()]

    with pytest.raises(NotAuthenticatedException):
        asyncio.run(Collecteur(ClientExpire(), ouvrir(tmp_path), 1).cycle(0))


# La collecte d'un compte met jusqu'à 5 secondes à s'arrêter : d'ici là, elle doit déjà ne plus rien lire ni écrire


def partir_pendant(base, vehicule, lecture):
    """L'utilisateur se déconnecte pendant que Renault prépare sa réponse."""
    lire = getattr(vehicule, lecture)

    async def lire_puis_partir():
        with base.cnx:
            base.cnx.execute("DELETE FROM connexions_renault")
        return await lire()

    setattr(vehicule, lecture, lire_puis_partir)


def test_depart_pendant_la_recherche_des_voitures(tmp_path):
    base = ouvrir(tmp_path)
    clio = FauxVehicule("VF1ATEST000001234", COCKPIT, POSITION)
    partir_pendant(base, clio, "get_details")
    asyncio.run(Collecteur(FauxClient([clio]), base, 1).cycle(0))
    assert base.vehicules(1) == {} and clio.appels == 0


def test_depart_pendant_un_releve(tmp_path):
    base = ouvrir(tmp_path)
    clio, zoe = (FauxVehicule(vin, COCKPIT, POSITION) for vin in ("VF1ATEST000001234", "VF1BTEST000004321"))
    collecteur = Collecteur(FauxClient([clio, zoe]), base, 1)
    asyncio.run(collecteur.lister())
    partir_pendant(base, clio, "get_location")
    collecteur.prochaine_liste = DELAI_LISTE
    asyncio.run(collecteur.cycle(0))
    assert releves(base) == [] and (clio.appels, zoe.appels) == (1, 0)


def test_depart_pendant_un_essai(tmp_path, monkeypatch):
    monkeypatch.setattr(Collecteur, "enregistrer_vehicule", ENREGISTRER)
    base = ouvrir(tmp_path)
    clio, zoe = (FauxVehicule(vin, COCKPIT, POSITION) for vin in ("VF1ATEST000001234", "VF1BTEST000004321"))
    partir_pendant(base, clio, "get_cockpit")
    asyncio.run(Collecteur(FauxClient([clio, zoe]), base, 1).cycle(0))
    # Le numéro d'une voiture effacée peut être repris par celle d'un autre compte : ne plus rien noter
    assert [transmet for _, _, transmet in base.vehicules(1).values()] == [None, None]
    assert zoe.appels == 0


def test_plus_de_recherche_apres_un_depart(tmp_path):
    base, client = ouvrir(tmp_path), FauxClient([FauxVehicule("VF1ATEST000001234", COCKPIT, POSITION)])
    collecteur = Collecteur(client, base, 1)
    asyncio.run(collecteur.cycle(0))
    with base.cnx:
        base.cnx.execute("DELETE FROM connexions_renault")
    asyncio.run(collecteur.cycle(DELAI_LISTE))
    assert client.listes == 1


def test_voitures_deja_lues_gardees_si_le_quota_est_depasse(tmp_path):
    base = ouvrir(tmp_path)
    clio, zoe = (FauxVehicule(vin, COCKPIT, POSITION) for vin in ("VF1ATEST000001234", "VF1BTEST000004321"))

    async def quota():
        raise QuotaLimitException("err.func.wired.overloaded", "quota")

    zoe.get_details = quota
    with pytest.raises(QuotaLimitException):
        asyncio.run(Collecteur(FauxClient([clio, zoe]), base, 1).cycle(0))
    assert list(base.vehicules(1)) == ["VF1ATEST000001234"]


# Image de la voiture

IMAGE, AUTRE_IMAGE = "https://3dv.renault.com/x?configuration=BLEU", "https://3dv.renault.com/x?configuration=ROUGE"


@pytest.fixture
def photos(monkeypatch):
    """Ce que chaque adresse renvoie, et les adresses demandées."""
    photos = SimpleNamespace(reponses={IMAGE: b"bleue", AUTRE_IMAGE: b"rouge"}, demandes=[], pendant=lambda: None)

    async def telecharger(adresse):
        photos.demandes.append(adresse)
        photos.pendant()
        if isinstance(reponse := photos.reponses[adresse], Exception):
            raise reponse
        return reponse

    monkeypatch.setattr(image, "telecharger", telecharger)
    return photos


def images(reglages):
    return [contenu for contenu, in lire(reglages, "SELECT contenu FROM images")]


def test_image_des_voitures_choisies_seulement(reglages, renault, photos):
    renault.comptes["alice"] = personne(voiture("VF1ATEST000001234", image=IMAGE), voiture("VF1BTEST000004321", image=AUTRE_IMAGE))
    connecter(reglages, renault, ALICE, "alice")
    collecter(
        reglages, listees(reglages, 1), lambda: photos.demandes == [], lambda: choisir(reglages, "VF1ATEST000001234"),
        lambda: images(reglages) == [b"bleue"],
    )
    assert photos.demandes == [IMAGE]


@pytest.mark.parametrize("reponse", [None, TimeoutError(IMAGE), ImageRefusee("réponse 400"), RuntimeError(IMAGE)], ids=repr)
def test_sans_image_le_releve_est_enregistre(reglages, renault, photos, caplog, reponse):
    caplog.set_level("INFO", logger="retro")
    photos.reponses[IMAGE] = reponse
    renault.comptes["alice"] = personne(voiture("VF1ATEST000001234", image=reponse and IMAGE))
    connecter(reglages, renault, ALICE, "alice")
    collecter(
        reglages, listees(reglages, 1), lambda: choisir(reglages, "VF1ATEST000001234"),
        lambda: "image" in caplog.text, lambda: kilometrages(reglages, ALICE) == [5689],
    )
    assert images(reglages) == [] and statut(reglages, ALICE) == ("active", 1)
    assert ("My Renault ne donne pas d'image" in caplog.text) == (reponse is None)
    assert "BLEU" not in caplog.text and "VF1ATEST" not in caplog.text


def test_image_d_une_voiture_non_connectee(reglages, renault, photos):
    renault.comptes["alice"] = personne(voiture("VF1ATEST000001234", transmet=False, image=IMAGE))
    connecter(reglages, renault, ALICE, "alice")
    collecter(reglages, listees(reglages, 1), lambda: choisir(reglages, "VF1ATEST000001234"), lambda: images(reglages) == [b"bleue"])


class VoitureEnPhoto(FauxVehicule):
    def __init__(self, vin="VF1ATEST000001234", adresse=IMAGE):
        super().__init__(vin, COCKPIT, POSITION)
        self.details.get_picture = lambda: adresse


def test_image_demandee_une_fois_puis_seulement_si_elle_change(tmp_path, photos):
    base = ouvrir(tmp_path)
    client = FauxClient([VoitureEnPhoto()])
    collecteur = Collecteur(client, base, 1)
    enregistrees = lambda: base.cnx.execute("SELECT contenu FROM images").fetchall()  # noqa: E731
    for horloge in (0, 600, DELAI_LISTE, DELAI_LISTE + 600):
        asyncio.run(collecteur.cycle(horloge))
    asyncio.run(Collecteur(client, base, 1).cycle(0))  # après un redémarrage
    assert photos.demandes == [IMAGE]

    client.vehicules = [VoitureEnPhoto(adresse=AUTRE_IMAGE)]
    asyncio.run(collecteur.cycle(2 * DELAI_LISTE))
    assert enregistrees() == [(b"rouge",)]

    # Renault retire parfois une image : la précédente reste, et un essai par jour suffit
    client.vehicules, photos.reponses[IMAGE] = [VoitureEnPhoto()], ImageRefusee("réponse 400")
    for horloge in (3 * DELAI_LISTE, 3 * DELAI_LISTE + 600):
        asyncio.run(collecteur.cycle(horloge))
    assert enregistrees() == [(b"rouge",)]
    assert photos.demandes == [IMAGE, AUTRE_IMAGE, IMAGE]


def test_image_arrivee_apres_un_depart_jamais_enregistree(tmp_path, photos):
    base = ouvrir(tmp_path)

    def partir():
        with base.cnx:
            base.cnx.execute("DELETE FROM connexions_renault")

    photos.pendant = partir
    asyncio.run(Collecteur(FauxClient([VoitureEnPhoto()]), base, 1).cycle(0))
    assert photos.demandes == [IMAGE]
    assert base.cnx.execute("SELECT * FROM images").fetchall() == []
