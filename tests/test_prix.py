"""Prix des carburants publiés par l'État. Les fichiers sont inventés, à la forme des vrais."""

import asyncio
import gzip
import io
import json
import zipfile
from datetime import date, datetime, timedelta

import aiohttp
import pytest

from retro import prix
from retro.base import Base, Etat

JOUR = date(2026, 12, 23)
STATION = """<pdv id="69000001" latitude="4574850" longitude="484670.0" cp="69000" pop="R">
  <adresse>1 rue  de l'Exemple</adresse><ville>LYON</ville>
  <prix nom="E10" id="5" maj="2026-12-23T08:30:12" valeur="1.789"/><prix nom="Gazole" id="1" maj="2026-12-22 07:00:00" valeur="1.659"/>
</pdv>"""


def archive(*stations, xml=None):
    contenu = xml or f'<?xml version="1.0" encoding="UTF-8"?><pdv_liste>{"".join(stations)}</pdv_liste>'
    memoire = io.BytesIO()
    with zipfile.ZipFile(memoire, "w", zipfile.ZIP_DEFLATED) as fichiers:
        fichiers.writestr("PrixCarburants.xml", contenu)
    return memoire.getvalue()


def ouvrir(chemin):
    return json.loads(gzip.decompress(chemin.read_bytes()))


def test_stations_et_prix_lus():
    stations, trouves = prix.analyser(archive(STATION), JOUR)
    assert stations == {"69000001": [4.8467, 45.7485, "1 rue de l'Exemple", "LYON"]}
    assert {nom: valeurs for nom, valeurs in trouves.items() if valeurs} == {
        "E10": {"69000001": [1789, "2026-12-23T08:30"]}, "Gazole": {"69000001": [1659, "2026-12-22T07:00"]},
    }


@pytest.mark.parametrize(("avant", "apres"), [
    ('latitude="4574850"', 'latitude=""'),  # observé : position absente
    ('latitude="4574850" longitude="484670.0"', 'latitude="0" longitude="0"'),
    ('latitude="4574850"', 'latitude="nan"'),
    ('latitude="4574850"', 'latitude="inf"'),
    ('id="69000001"', 'id="../../x"'),
    ("2026-12-23T08:30:12", "2009-04-17T17:45:00"),  # observé : prix abandonné
    ('valeur="1.789"', 'valeur="0"'),
    ('valeur="1.789"', 'valeur="1789"'),
    ('valeur="1.789"', 'valeur="inf"'),
    ('maj="2026-12-23T08:30:12"', 'maj="2026-99-99T99:99"'),
])
def test_station_mal_remplie_ignoree(avant, apres):
    assert avant in STATION
    autre = STATION.replace("69000001", "69000002")
    _, trouves = prix.analyser(archive(STATION.replace(avant, apres), autre), JOUR)
    assert list(trouves["E10"]) == ["69000002"]


def test_prix_ancien_station_encore_connue():
    """Le GPL change rarement : sans elle, le site choisirait une station voisine."""
    _, trouves = prix.analyser(archive(STATION.replace("2026-12-23T08:30:12", "2026-08-01T08:30:12")), JOUR)
    assert trouves["E10"] == {"69000001": [None, "2026-08-01T08:30"]}


@pytest.mark.parametrize("contenu", [
    b"<!doctype html><p>Fichier absent</p>",  # réponse de la source, avec le statut 200, pour une date qu'elle n'a pas
    archive(STATION)[:-40],
    archive(STATION)[:60] + bytes(20) + archive(STATION)[80:],  # abîmée en route
    archive(xml="<pdv_liste><pdv>"),
    archive(),
])
def test_reponse_inattendue_refusee(tmp_path, contenu):
    with pytest.raises(prix.PrixIllisibles):
        prix.enregistrer(tmp_path / "prix", JOUR, contenu)
    assert prix.fichier_du_jour(tmp_path / "prix", JOUR, "E10") is None


def test_archive_demesuree_refusee(monkeypatch):
    monkeypatch.setattr(prix, "TAILLE_OUVERTE", 100)
    with pytest.raises(prix.PrixIllisibles):
        prix.analyser(archive(STATION), JOUR)


def test_journee_en_cours_puis_terminee(tmp_path):
    dossier = tmp_path / "prix"
    prix.enregistrer(dossier, JOUR, archive(STATION.replace("1.789", "1.700")), provisoire=True)
    assert JOUR in prix.manquants(dossier, JOUR + timedelta(days=1))
    assert ouvrir(prix.fichier_du_jour(dossier, JOUR, "E10"))["69000001"][0] == 1700
    prix.enregistrer(dossier, JOUR, archive(STATION))
    assert JOUR not in prix.manquants(dossier, JOUR + timedelta(days=1))
    assert ouvrir(prix.fichier_du_jour(dossier, JOUR, "E10"))["69000001"][0] == 1789
    assert sorted(f.name for f in dossier.iterdir()) == ["2026-12-23", "stations.json.gz"]


def test_station_fermee_encore_connue(tmp_path):
    dossier, autre = tmp_path / "prix", STATION.replace("69000001", "69000002")
    prix.enregistrer(dossier, JOUR, archive(STATION), provisoire=True)
    prix.enregistrer(dossier, JOUR + timedelta(days=1), archive(autre), provisoire=True)
    # Un jour ancien, rattrapé plus tard, ne remplace pas une adresse récente
    prix.enregistrer(dossier, JOUR - timedelta(days=9), archive(autre.replace("LYON", "ANCIENNE")))
    assert {n: s[3] for n, s in ouvrir(dossier / "stations.json.gz").items()} == {"69000001": "LYON", "69000002": "LYON"}


def test_liste_des_stations_abimee_remplacee(tmp_path):
    dossier = tmp_path / "prix"
    prix.enregistrer(dossier, JOUR, archive(STATION))
    stations = dossier / "stations.json.gz"
    abimee = stations.read_bytes()
    stations.write_bytes(abimee[:10] + b"\xff" * 20 + abimee[30:])
    prix.enregistrer(dossier, JOUR + timedelta(days=1), archive(STATION))
    assert list(ouvrir(stations)) == ["69000001"]


def test_anciens_prix_retires(tmp_path):
    dossier = tmp_path / "prix"
    for nom in ("2024-01-01", "2024-01-01-provisoire", "en-cours-abc", "2025-12-23"):
        (dossier / nom).mkdir(parents=True)
    (dossier / "stations.json.gz").touch()
    prix.ranger(dossier, JOUR)
    assert sorted(f.name for f in dossier.iterdir()) == ["2025-12-23", "stations.json.gz"]


@pytest.fixture
def source(monkeypatch):
    """Remplace la source : elle a tous les jours, sauf ceux de `absents`."""
    demandes, absents = [], set()

    async def telecharger(chemin):
        demandes.append(chemin)
        return b"<!doctype html>" if chemin in absents else archive(STATION)

    monkeypatch.setattr(prix, "telecharger", telecharger)
    monkeypatch.setattr(prix, "PAUSE", 0)
    return demandes, absents


def test_jours_manquants_rattrapes(tmp_path, source):
    demandes, absents = source
    absents.add("jour/20261220")
    maintenant = datetime(2026, 12, 24, 0, 30, tzinfo=prix.PARIS)  # encore le 23 à l'heure UTC
    asyncio.run(prix.actualiser(tmp_path, maintenant))
    assert demandes[:2] == ["instantane", "jour/20261223"] and len(demandes) == 1 + prix.JOURS_DISPONIBLES
    demandes.clear()
    asyncio.run(prix.actualiser(tmp_path, maintenant))
    assert demandes == ["instantane", "jour/20261220"]


def test_un_jour_en_panne_n_empeche_pas_les_autres(tmp_path, source, monkeypatch):
    demandes, _ = source
    normale = prix.telecharger

    async def telecharger(chemin):
        contenu = await normale(chemin)
        if chemin in ("instantane", "jour/20261223"):
            raise TimeoutError
        return contenu

    monkeypatch.setattr(prix, "telecharger", telecharger)
    maintenant = datetime(2026, 12, 24, 12, tzinfo=prix.PARIS)
    assert asyncio.run(prix.actualiser(tmp_path, maintenant)) is False  # à réessayer bientôt
    assert prix.manquants(tmp_path, maintenant.date()) == [JOUR]


def test_reseau_coupe_vite_abandonne(tmp_path, monkeypatch):
    demandes = []

    async def telecharger(chemin):
        demandes.append(chemin)
        raise aiohttp.ClientConnectionError

    monkeypatch.setattr(prix, "telecharger", telecharger)
    monkeypatch.setattr(prix, "PAUSE", 0)
    assert asyncio.run(prix.actualiser(tmp_path, datetime(2026, 12, 24, 12, tzinfo=prix.PARIS))) is False
    assert len(demandes) == prix.PANNES_MAXIMUM


def test_rien_demande_sans_voiture_a_essence(tmp_path, source, monkeypatch):
    demandes, _ = source
    base = Base(tmp_path / "b.sqlite")
    voiture = base.vehicule(None, "VF1ATEST000001234", "Zoé", None, None, "2026-12-01T08:00:00+00:00")

    async def un_tour():
        tache = asyncio.create_task(prix.suivre_les_prix(base, tmp_path / "prix"))
        await asyncio.sleep(0.2)
        tache.cancel()

    base.enregistrer(voiture, Etat(100), "2026-12-01T08:00:00+00:00")
    asyncio.run(un_tour())
    assert demandes == []
    base.enregistrer(voiture, Etat(100, carburant=30), "2026-12-01T09:00:00+00:00")
    asyncio.run(un_tour())
    assert demandes[0] == "instantane"
    base.fermer()


def test_une_panne_n_arrete_pas_les_essais(tmp_path, monkeypatch, caplog):
    base = Base(tmp_path / "b.sqlite")
    essais = []

    async def en_panne(*_):
        essais.append(1)
        raise OSError("réseau coupé")

    monkeypatch.setattr(prix, "utiles", lambda _: True)
    monkeypatch.setattr(prix, "actualiser", en_panne)
    monkeypatch.setattr(prix, "APRES_UNE_PANNE", 0)

    async def scenario():
        tache = asyncio.create_task(prix.suivre_les_prix(base, tmp_path / "prix"))
        await asyncio.sleep(0.05)
        assert not tache.done()
        tache.cancel()

    asyncio.run(scenario())
    base.fermer()
    assert len(essais) > 1 and "Prix des carburants indisponibles" in caplog.text


# Ce que le site en reçoit


def test_prix_donnes_pour_la_france_entiere(tmp_path, connecte):
    api = connecte(tmp_path / "b.sqlite")
    assert [api.get(f"/api/prix/{chemin}").status_code for chemin in ("stations", "2026-12-23/E10")] == [404, 404]
    prix.enregistrer(tmp_path / "prix", JOUR, archive(STATION))
    assert api.get("/api/prix/stations").json() == {"69000001": [4.8467, 45.7485, "1 rue de l'Exemple", "LYON"]}
    assert api.get("/api/prix/2026-12-23/E10").json() == {"69000001": [1789, "2026-12-23T08:30"]}
    assert "X-Provisoire" not in api.get("/api/prix/2026-12-23/E10").headers
    prix.enregistrer(tmp_path / "prix", JOUR + timedelta(days=2), archive(STATION), provisoire=True)
    assert "X-Provisoire" in api.get("/api/prix/2026-12-25/E10").headers  # le site ne doit pas le garder
    (tmp_path / "prix" / "2026-12-23" / "SP98.json.gz").write_bytes(b"")  # coupure de courant pendant l'écriture
    assert api.get("/api/prix/2026-12-23/SP98").status_code == 404
    assert [api.get(f"/api/prix/{chemin}").status_code for chemin in ("2026-12-23/Kerosene", "..%2f..%2fb/E10", "2026-12-24/E10")] == [422, 404, 404]
