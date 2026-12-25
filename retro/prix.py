"""Prix des carburants, que l'État publie chaque jour pour toutes les stations de France.

https://www.prix-carburants.gouv.fr/rubrique/opendata/ (Licence ouverte)

Rétro télécharge la France entière, et le navigateur y cherche lui-même la station : le serveur n'apprend pas où la voiture
s'est arrêtée (ENF-36). Rangés à côté de la base, ces fichiers publics ne contiennent rien sur les utilisateurs :

    prix/stations.json.gz                  { numéro : [longitude, latitude, adresse, ville] }
    prix/2026-12-24/E10.json.gz            { numéro : [millièmes d'euro ou null, date du prix à Paris] }
    prix/2026-12-25-provisoire/E10.json.gz la journée en cours, remplacée une fois terminée
"""

import asyncio
import gzip
import io
import json
import logging
import os
import re
import shutil
import tempfile
import zipfile
import zlib
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal, get_args
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

import aiohttp

from retro.base import Base

journal = logging.getLogger("retro.prix")

SOURCE = "https://donnees.roulez-eco.fr/opendata"
Carburant = Literal["E10", "SP95", "SP98", "E85", "Gazole", "GPLc"]
CARBURANTS = get_args(Carburant)
PARIS = ZoneInfo("Europe/Paris")

DELAI = 60
# Observés : 1,2 Mo, et 15 Mo une fois ouvert
TAILLE_MAXIMALE, TAILLE_OUVERTE = 20 * 1024 * 1024, 200 * 1024 * 1024
# La source ne garde que 30 jours. Le dernier pourrait disparaître pendant le téléchargement.
JOURS_DISPONIBLES = 29
# Au-delà, un prix n'est plus donné, mais on sait encore que la station vend ce carburant : celui du GPL change peu.
# Plus ancien encore, il est abandonné : certains datent de 2009.
JOURS_VALABLES, JOURS_CONNUS = 60, 400
# Les relevés, et donc les pleins, ne sont jamais gardés plus de 24 mois
JOURS_GARDES = 740
# Entre deux lectures de la journée en cours, puis entre deux fichiers, pour ne pas presser la source
DELAI_LECTURE, PAUSE = 3 * 3600, 2
# Demandes ratées avant de conclure que le réseau est coupé
PANNES_MAXIMUM = 3
APRES_UNE_PANNE = 30 * 60

Stations = dict[str, list]
Prix = dict[str, dict[str, list]]


class PrixIllisibles(Exception):
    pass


def dossier_des_prix(base: Path) -> Path:
    return base.parent / "prix"


def ouvrir(archive: bytes) -> bytes:
    """Le seul fichier de l'archive. Pour une date qu'elle n'a pas, la source répond par une page web."""
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as fichiers:
            (fichier,) = fichiers.infolist()
            if fichier.file_size > TAILLE_OUVERTE:
                raise PrixIllisibles("fichier trop lourd")
            return fichiers.read(fichier)
    except (zipfile.BadZipFile, zlib.error, EOFError, ValueError) as exc:
        raise PrixIllisibles("archive inattendue") from exc


def analyser(archive: bytes, jour: date) -> tuple[Stations, Prix]:
    """Stations et prix utilisables, par carburant. Une station mal remplie est ignorée."""
    stations: Stations = {}
    prix: Prix = {carburant: {} for carburant in CARBURANTS}
    ancien, abandonne = ((jour - timedelta(days=ecart)).isoformat() for ecart in (JOURS_VALABLES, JOURS_CONNUS))
    try:
        for _, noeud in ElementTree.iterparse(io.BytesIO(ouvrir(archive))):
            if noeud.tag != "pdv":
                continue
            numero = noeud.get("id", "")
            try:
                # En cent-millièmes de degré. Zéro : la station n'a pas donné sa position.
                longitude, latitude = (round(float(noeud.get(nom, "")) / 1e5, 5) for nom in ("longitude", "latitude"))
            except ValueError:
                longitude = latitude = 0
            if re.fullmatch(r"\d{1,12}", numero) and latitude and abs(latitude) <= 90 and abs(longitude) <= 180:
                adresse, ville = (" ".join((noeud.findtext(nom) or "").split())[:120] for nom in ("adresse", "ville"))
                stations[numero] = [longitude, latitude, adresse, ville]
                for offre in noeud.iterfind("prix"):
                    maj = offre.get("maj", "").replace(" ", "T")[:16]
                    try:
                        millimes = round(float(offre.get("valeur", "")) * 1000)
                        datetime.fromisoformat(maj)
                    except (ValueError, OverflowError):
                        continue
                    if offre.get("nom") in prix and 0 < millimes < 10_000 and maj >= abandonne:
                        prix[offre.get("nom")][numero] = [millimes if maj >= ancien else None, maj]
            noeud.clear()
    except ElementTree.ParseError as exc:
        raise PrixIllisibles("contenu illisible") from exc
    if not any(prix.values()):
        raise PrixIllisibles("aucun prix")
    return stations, prix


def ecrire(chemin: Path, contenu: object) -> None:
    """D'un coup : le site ne lit jamais un fichier à moitié écrit."""
    with tempfile.NamedTemporaryFile(dir=chemin.parent, delete=False) as provisoire:
        provisoire.write(gzip.compress(json.dumps(contenu, ensure_ascii=False, separators=(",", ":")).encode()))
        provisoire.flush()
        os.fsync(provisoire.fileno())  # sinon, après une coupure de courant, le fichier peut exister mais être vide
    Path(provisoire.name).replace(chemin)


def enregistrer(dossier: Path, jour: date, archive: bytes, *, provisoire: bool = False) -> None:
    stations, prix = analyser(archive, jour)
    dossier.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Une station fermée reste connue : un plein ancien a pu y être fait. Un jour ancien ne remplace pas une adresse récente.
    connues = lire(dossier / "stations.json.gz") or {}
    ecrire(dossier / "stations.json.gz", connues | stations if provisoire or not connues else stations | connues)
    destination = dossier / (f"{jour}-provisoire" if provisoire else f"{jour}")
    if provisoire:
        destination.mkdir(exist_ok=True)
        for carburant, valeurs in prix.items():
            ecrire(destination / f"{carburant}.json.gz", valeurs)
        return
    # Le nom définitif n'apparaît qu'une fois le jour complet : c'est lui qui dit qu'il n'est plus à télécharger
    en_cours = Path(tempfile.mkdtemp(dir=dossier, prefix="en-cours-"))
    for carburant, valeurs in prix.items():
        ecrire(en_cours / f"{carburant}.json.gz", valeurs)
    en_cours.rename(destination)
    shutil.rmtree(dossier / f"{jour}-provisoire", ignore_errors=True)


def lire(chemin: Path) -> dict | None:
    try:
        return json.loads(gzip.decompress(chemin.read_bytes()))
    except (OSError, ValueError, EOFError, zlib.error):  # abîmé : comme absent, il sera remplacé
        return None


def fichier_du_jour(dossier: Path, jour: date, carburant: Carburant) -> Path | None:
    for nom in (f"{jour}", f"{jour}-provisoire"):
        if (chemin := dossier / nom / f"{carburant}.json.gz").is_file():
            return chemin
    return None


def manquants(dossier: Path, aujourdhui: date) -> list[date]:
    """Jours terminés à télécharger, du plus récent au plus ancien."""
    jours = [aujourdhui - timedelta(days=ecart) for ecart in range(1, JOURS_DISPONIBLES + 1)]
    return [jour for jour in jours if not (dossier / f"{jour}").is_dir()]


def ranger(dossier: Path, aujourdhui: date) -> None:
    """Retire les prix trop anciens, et ce qu'un arrêt a laissé en plan."""
    limite = (aujourdhui - timedelta(days=JOURS_GARDES)).isoformat()
    for enfant in dossier.glob("*"):
        if enfant.is_dir() and (enfant.name.startswith("en-cours-") or enfant.name[:10] < limite):
            shutil.rmtree(enfant, ignore_errors=True)


async def telecharger(chemin: str) -> bytes:
    async with (
        aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=DELAI), cookie_jar=aiohttp.DummyCookieJar()) as web,
        web.get(f"{SOURCE}/{chemin}", allow_redirects=False) as reponse,
    ):
        if reponse.status != 200:
            raise PrixIllisibles(f"réponse {reponse.status}")
        contenu = bytearray()
        async for morceau in reponse.content.iter_chunked(64 * 1024):
            contenu += morceau
            if len(contenu) > TAILLE_MAXIMALE:
                raise PrixIllisibles("fichier trop lourd")
    return bytes(contenu)


async def actualiser(dossier: Path, maintenant: datetime) -> bool:
    """Prix du moment, puis jours terminés qui manquent. Faux si le réseau a manqué : à réessayer bientôt."""
    aujourdhui, pannes = maintenant.astimezone(PARIS).date(), 0
    await asyncio.to_thread(ranger, dossier, aujourdhui)
    for jour in (aujourdhui, *manquants(dossier, aujourdhui)):
        provisoire = jour == aujourdhui
        try:
            archive = await telecharger("instantane" if provisoire else f"jour/{jour:%Y%m%d}")
            await asyncio.to_thread(enregistrer, dossier, jour, archive, provisoire=provisoire)
        except (PrixIllisibles, aiohttp.ClientError, TimeoutError) as exc:  # les autres jours sont peut-être disponibles
            journal.warning("Prix des carburants du %s indisponibles (%s), nouvel essai plus tard", jour, exc or type(exc).__name__)
            pannes += not isinstance(exc, PrixIllisibles)
            if pannes == PANNES_MAXIMUM:
                break
        await asyncio.sleep(PAUSE)
    return not pannes


def utiles(base: Base) -> bool:
    """Rien n'est téléchargé si aucune voiture ne transmet son carburant."""
    return bool(base.cnx.execute("SELECT EXISTS (SELECT 1 FROM releves WHERE carburant > 0)").fetchone()[0])


async def suivre_les_prix(base: Base, dossier: Path) -> None:
    """Une panne n'arrête ni la collecte ni les essais suivants."""
    while True:
        pause = 60
        try:
            if utiles(base):
                pause = DELAI_LECTURE if await actualiser(dossier, datetime.now(PARIS)) else APRES_UNE_PANNE
        except Exception as exc:
            pause = APRES_UNE_PANNE
            journal.warning("Prix des carburants indisponibles (%s), nouvel essai dans %d s", type(exc).__name__, pause)
        await asyncio.sleep(pause)
