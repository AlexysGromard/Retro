"""Site et API de lecture des relevés (jalon J1).

    uv run python -m retro.api   # sans la collecte ; « python -m retro » lance tout

Il faut une session pour lire les relevés (retro/acces.py). L'API n'écoute que sur
127.0.0.1, ouvre les relevés en lecture seule et ne renvoie ni VIN ni accès My Renault.
Elle ne parle pas aux voitures : le collecteur envoie les commandes demandées (retro/commandes.py).
"""

import asyncio
import gzip
import logging
import socket
import sqlite3
import sys
import zlib
from collections.abc import AsyncIterator, Callable, Coroutine, Iterator
from contextlib import asynccontextmanager, closing, nullcontext
from dataclasses import asdict, astuple
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Any

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi import Path as DansAdresse
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import AwareDatetime, BaseModel, ConfigDict
from pydantic.alias_generators import to_camel
from starlette.concurrency import run_in_threadpool
from starlette.middleware.body_limit import RequestBodyLimitMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.types import Lifespan

from retro.acces import Connectee, CorrectionChiffree, proteger
from retro.base import ID_MAXIMUM
from retro.commandes import Commande, Resultat
from retro.commandes import lire as lire_commandes
from retro.comptes import Comptes
from retro.connexion import Connexions
from retro.positions import encoder
from retro.prix import Carburant, dossier_des_prix, fichier_du_jour
from retro.reglages import Mentions, Reglages

journal = logging.getLogger("retro.api")

# Entre deux effacements des trajets trop anciens, ou de positions qui n'ont pas pu être effacées des fichiers
DELAI_EFFACEMENT = 10 * 60

DOSSIER_SITE = Path(__file__).resolve().parent.parent / "site"
PAGES = DOSSIER_SITE / "dist"  # site construit par « npm run build »
CARTE = DOSSIER_SITE / "public" / "carte"  # fond de carte téléchargé par outils/carte.sh
CONSTRUIRE = "lancez « npm ci && npm run build » dans le dossier site"

# Le navigateur ne charge que les fichiers de Rétro (ENF-36), et aucun autre site ne peut afficher la page
# Les images « data: » et « blob: » sont les icônes de MapLibre
POLITIQUE = "default-src 'self'; img-src 'self' data: blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
# Une passkey tient en quelques Ko, et rien d'autre n'est envoyé à l'API
TAILLE_MAXIMALE = 64 * 1024
# Temps laissé au relevé et aux réponses en cours quand on arrête Rétro
DELAI_ARRET = 5


class Modele(BaseModel):
    """Réponse de l'API, en camelCase comme les types du site (site/src/donnees/types.ts)."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class Vehicule(Modele):
    id: int
    modele: str | None
    connecte: bool  # False si le véhicule ne transmet aucune donnée (EF-42)
    image: bool  # False si Renault n'en a pas donné


class Position(Modele):
    chiffree: str  # en base64, lisible par le seul navigateur de l'utilisateur (retro/positions.py)
    transmise_le: datetime | None


class Etat(Modele):
    releve_le: datetime
    kilometrage: float | None
    autonomie_km: float | None
    carburant_l: float | None
    position: Position | None


class PalierKilometrage(Modele):
    """Période pendant laquelle le kilométrage n'a pas changé."""

    kilometrage: float
    depuis: datetime
    jusqua: datetime


class Niveau(Modele):
    """Période pendant laquelle la jauge et le compteur n'ont pas changé."""

    depuis: datetime
    jusqua: datetime
    kilometrage: float | None
    litres: float
    autonomie_km: float | None


class Correction(Modele):
    vu_le: datetime
    chiffree: str  # en base64, lisible par le seul navigateur de l'utilisateur


class Reservoir(Modele):
    carburant: Carburant | None  # choisi par l'utilisateur
    niveaux: list[Niveau]
    corrections: list[Correction]


class CarburantChoisi(BaseModel):
    carburant: Carburant


class PleinCorrige(Modele):
    vu_le: AwareDatetime
    chiffree: CorrectionChiffree | None


class DerniereCommande(Modele):
    numero: int
    commande: Commande
    resultat: Resultat


class Commandes(Modele):
    possibles: list[Commande]  # celles que la voiture accepte (EF-42)
    attente: int  # secondes avant de pouvoir en envoyer une autre (ENF-06)
    derniere: DerniereCommande | None


class CommandeChoisie(BaseModel):
    commande: Commande


class CommandeDemandee(BaseModel):
    numero: int


class Releve(Modele):
    """Ce que le véhicule a transmis pendant une période ; None pour ce qui n'a pas pu être lu."""

    depuis: datetime
    jusqua: datetime
    kilometrage: float | None
    autonomie_km: float | None
    carburant_l: float | None
    position: Position | None


def lire_base(requete: Request) -> Iterator[sqlite3.Connection]:
    chemin: Path = requete.app.state.base
    uri = f"{chemin.resolve().as_uri()}?mode=ro"
    # Les routes synchrones tournent dans plusieurs fils d'exécution, d'où check_same_thread
    with closing(sqlite3.connect(uri, uri=True, timeout=2, check_same_thread=False)) as cnx:
        cnx.row_factory = sqlite3.Row
        yield cnx


Lecture = Annotated[sqlite3.Connection, Depends(lire_base)]


def verifier_proprietaire(vehicule_id: Annotated[int, DansAdresse(ge=1, le=ID_MAXIMUM)], session: Connectee, cnx: Lecture) -> int:
    """Même réponse pour la voiture d'un autre et pour une voiture qui n'existe pas (ENF-01)."""
    if not cnx.execute("SELECT 1 FROM vehicules WHERE id = ? AND utilisateur_id = ?", (vehicule_id, session.utilisateur)).fetchone():
        raise HTTPException(404, "Véhicule inconnu")
    return vehicule_id


# À utiliser dans toute adresse qui désigne une voiture
SonVehicule = Annotated[int, Depends(verifier_proprietaire)]


def lire_date(texte: str | None) -> datetime | None:
    """Date fournie par le véhicule ; None si elle est absente, illisible ou sans fuseau horaire."""
    try:
        date = datetime.fromisoformat(texte or "")
    except ValueError:
        return None
    return date if date.tzinfo else None


def lire_position(ligne: sqlite3.Row) -> Position | None:
    if ligne["position"] is None:
        return None
    return Position(chiffree=encoder(ligne["position"]), transmise_le=lire_date(ligne["position_le"]))


def prix_ranges(chemin: Path | None) -> Response:
    """Fichier déjà compressé (retro/prix.py), que le navigateur ouvre lui-même."""
    entetes = {"Content-Encoding": "gzip"}
    if chemin and chemin.parent.name.endswith("-provisoire"):
        entetes["X-Provisoire"] = "1"  # le site le relira
    try:
        contenu = chemin.read_bytes() if chemin else b""
        if gzip.decompress(contenu):  # vide ou abîmé : comme absent, sinon il bloquerait l'affichage de tous les pleins
            return Response(contenu, media_type="application/json", headers=entetes)
    except (OSError, EOFError, zlib.error):
        pass
    raise HTTPException(404, "Prix inconnus")


def en_utc(date: datetime) -> str:
    """Même écriture que le collecteur, pour comparer les dates dans la base."""
    try:
        return date.astimezone(UTC).isoformat(timespec="seconds")
    except OverflowError:
        raise HTTPException(422, "Date hors limites") from None


def creer_api(
    base: Path,
    origine: str = "http://localhost:8000",
    site: Path = PAGES,
    carte: Path = CARTE,
    vie: Lifespan[FastAPI] | None = None,
    mentions: Mentions = Mentions(),
) -> FastAPI:
    comptes = Comptes(base, origine)
    connexions = Connexions(comptes)
    prix = dossier_des_prix(base)

    @asynccontextmanager
    async def vivre(api: FastAPI) -> AsyncIterator[None]:
        effacement = asyncio.create_task(effacer())
        async with vie(api) if vie else nullcontext():
            yield
        effacement.cancel()
        await connexions.fermer()

    async def effacer() -> None:
        while True:
            await asyncio.sleep(DELAI_EFFACEMENT)
            for effacer_encore in (comptes.effacer_perime, comptes.effacer_le_clair):
                try:
                    await run_in_threadpool(effacer_encore)
                except Exception:  # une panne imprévue ne doit pas arrêter les essais suivants
                    journal.exception("D'anciennes positions n'ont pas pu être effacées, nouvel essai plus tard")

    # Pas de documentation interactive : elle charge ses scripts chez un tiers (ENF-36)
    api = FastAPI(title="Rétro", docs_url=None, redoc_url=None, openapi_url=None, lifespan=vivre)
    api.state.base, api.state.connexions = base, connexions
    # Du plus proche des routes au plus extérieur : session, taille, nom d'hôte, en-têtes
    proteger(api, comptes, connexions)
    api.add_middleware(RequestBodyLimitMiddleware, max_body_size=TAILLE_MAXIMALE)
    # Refuser les autres noms empêche un site malveillant d'atteindre l'API
    # en faisant pointer son propre domaine vers cet ordinateur (DNS rebinding)
    noms = ["localhost", "127.0.0.1"] if comptes.domaine == "localhost" else [comptes.domaine]
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=noms)

    @api.middleware("http")
    async def proteger_reponse(requete: Request, suite) -> Response:
        reponse = await suite(requete)
        # Le navigateur ne garde ni les données, ni les zones de carte regardées. Le site est revérifié à chaque visite.
        chemin = requete.url.path
        reponse.headers["Cache-Control"] = "no-store" if chemin.startswith("/api/") or chemin.endswith(".pmtiles") else "no-cache"
        reponse.headers["Content-Security-Policy"] = POLITIQUE
        reponse.headers["X-Content-Type-Options"] = "nosniff"
        reponse.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        if origine.startswith("https://"):
            reponse.headers["Strict-Transport-Security"] = "max-age=31536000"  # un an, sans jamais repasser par HTTP (ENF-07)
        return reponse

    @api.exception_handler(sqlite3.DatabaseError)
    async def base_illisible(requete: Request, exc: sqlite3.DatabaseError) -> JSONResponse:
        journal.warning("Base illisible : %s", exc)
        return JSONResponse({"detail": "Base des relevés illisible"}, 500)

    @api.get("/api/mentions")
    def lire_mentions() -> Mentions:
        """Lisible sans compte : il faut savoir à qui l'on confie ses données avant de les donner."""
        return mentions

    @api.get("/api/vehicules")
    def vehicules(session: Connectee, cnx: Lecture) -> list[Vehicule]:
        lignes = cnx.execute(
            # Une voiture qui n'est plus suivie, ou plus dans le compte My Renault, garde son historique
            "SELECT id, modele, transmet IS NOT 0 OR historique AS connecte, "
            "EXISTS (SELECT 1 FROM images WHERE vehicule_id = voitures.id) AS image FROM ("
            "SELECT *, EXISTS (SELECT 1 FROM releves WHERE vehicule_id = vehicules.id) AS historique "
            "FROM vehicules WHERE utilisateur_id = ?) AS voitures WHERE (presente AND suivi) OR historique ORDER BY presente AND suivi DESC, connecte DESC, id",
            (session.utilisateur,),
        )
        return [Vehicule(**ligne) for ligne in lignes]

    @api.get("/api/vehicules/{vehicule_id}/image")
    def image(vehicule_id: SonVehicule, cnx: Lecture) -> Response:
        ligne = cnx.execute("SELECT contenu FROM images WHERE vehicule_id = ?", (vehicule_id,)).fetchone()
        if ligne is None:
            raise HTTPException(404, "Pas d'image")
        return Response(ligne["contenu"], media_type="image/png")

    @api.get("/api/vehicules/{vehicule_id}/etat")
    def etat(vehicule_id: SonVehicule, cnx: Lecture) -> Etat | None:
        """Dernier état connu, ou null si le véhicule n'a aucun relevé."""
        # Un relevé peut être partiel : le compteur et la position viennent chacun
        # du dernier relevé qui les contient
        compteur = cnx.execute(
            "SELECT verifie_le, kilometrage, autonomie, carburant FROM releves WHERE vehicule_id = ? "
            "ORDER BY kilometrage IS NULL, id DESC LIMIT 1",
            (vehicule_id,),
        ).fetchone()
        if compteur is None:
            return None
        position = cnx.execute(
            "SELECT position, position_le FROM releves WHERE vehicule_id = ? AND position IS NOT NULL ORDER BY id DESC LIMIT 1",
            (vehicule_id,),
        ).fetchone()
        return Etat(
            releve_le=compteur["verifie_le"],
            kilometrage=compteur["kilometrage"],
            autonomie_km=compteur["autonomie"],
            carburant_l=compteur["carburant"],
            position=position and lire_position(position),
        )

    @api.get("/api/vehicules/{vehicule_id}/kilometrage")
    def kilometrage(vehicule_id: SonVehicule, cnx: Lecture) -> list[PalierKilometrage]:
        lignes = cnx.execute(
            "SELECT kilometrage, MIN(horodatage) AS depuis, MAX(verifie_le) AS jusqua FROM releves "
            "WHERE vehicule_id = ? AND kilometrage IS NOT NULL GROUP BY kilometrage ORDER BY depuis",
            (vehicule_id,),
        )
        return [PalierKilometrage(**ligne) for ligne in lignes]

    @api.get("/api/vehicules/{vehicule_id}/releves")
    def releves(
        vehicule_id: SonVehicule, cnx: Lecture, depuis: AwareDatetime, jusqua: AwareDatetime | None = None
    ) -> list[Releve]:
        """Relevés d'une période, du plus ancien au plus récent, avec de quoi reconstituer les trajets qui touchent ses bords.

        Avant elle, le dernier relevé, le dernier compteur et la dernière position disent d'où part le premier trajet.
        Après elle, les premiers montrent un trajet que Rétro n'a vu que plus tard, faute de relevés.
        """
        avant = "horodatage <= :debut", "horodatage DESC, id DESC"
        apres = "horodatage > :fin", "horodatage, id"
        bords = " UNION ALL ".join(
            f"SELECT * FROM (SELECT id FROM releves WHERE vehicule_id = :vehicule AND {ou} AND {connu} ORDER BY {ordre} LIMIT 1)"
            for ou, ordre in (avant, apres)
            for connu in ("TRUE", "kilometrage > 0", "position IS NOT NULL")  # zéro : valeur manquante
        )
        lignes = cnx.execute(
            "SELECT horodatage, verifie_le, kilometrage, autonomie, carburant, position, position_le FROM releves "
            f"WHERE vehicule_id = :vehicule AND (horodatage BETWEEN :debut AND :fin OR id IN ({bords})) ORDER BY horodatage, id",
            {"vehicule": vehicule_id, "debut": en_utc(depuis), "fin": en_utc(jusqua) if jusqua else "9999"},
        )
        return [
            Releve(
                depuis=ligne["horodatage"],
                jusqua=ligne["verifie_le"],
                kilometrage=ligne["kilometrage"],
                autonomie_km=ligne["autonomie"],
                carburant_l=ligne["carburant"],
                position=lire_position(ligne),
            )
            for ligne in lignes
        ]

    @api.get("/api/vehicules/{vehicule_id}/reservoir")
    def reservoir(vehicule_id: SonVehicule, cnx: Lecture) -> Reservoir:
        """Niveaux de carburant du plus ancien au plus récent : le navigateur y reconnaît les pleins (site/src/donnees/pleins.ts)."""
        niveaux: list[Niveau] = []
        for quand, verifie_le, *etat in cnx.execute(
            "SELECT horodatage, verifie_le, kilometrage, carburant, autonomie FROM releves "
            "WHERE vehicule_id = ? AND carburant > 0 ORDER BY horodatage, id",  # zéro : valeur manquante
            (vehicule_id,),
        ):
            dernier = niveaux[-1] if niveaux else None
            if dernier and [dernier.kilometrage, dernier.litres, dernier.autonomie_km] == etat:
                dernier.jusqua = datetime.fromisoformat(verifie_le)
            else:
                km, litres, autonomie = etat
                niveaux.append(Niveau(depuis=quand, jusqua=verifie_le, kilometrage=km, litres=litres, autonomie_km=autonomie))
        (carburant,) = cnx.execute("SELECT carburant FROM vehicules WHERE id = ?", (vehicule_id,)).fetchone()
        corrections = cnx.execute("SELECT vu_le, correction FROM pleins WHERE vehicule_id = ? ORDER BY vu_le", (vehicule_id,))
        return Reservoir(
            carburant=carburant,
            niveaux=niveaux,
            corrections=[Correction(vu_le=vu_le, chiffree=encoder(correction)) for vu_le, correction in corrections],
        )

    @api.put("/api/vehicules/{vehicule_id}/carburant", status_code=204)
    def choisir_carburant(requete: Request, vehicule_id: SonVehicule, choix: CarburantChoisi) -> None:
        comptes.choisir_carburant(requete.state.jeton, vehicule_id, choix.carburant)

    @api.put("/api/vehicules/{vehicule_id}/pleins", status_code=204)
    def corriger_plein(requete: Request, vehicule_id: SonVehicule, plein: PleinCorrige) -> None:
        comptes.corriger_plein(requete.state.jeton, vehicule_id, en_utc(plein.vu_le), plein.chiffree)

    @api.get("/api/vehicules/{vehicule_id}/commandes")
    def commandes(vehicule_id: SonVehicule, cnx: Lecture) -> Commandes:
        return Commandes(**asdict(lire_commandes(cnx, vehicule_id)))

    @api.post("/api/vehicules/{vehicule_id}/commandes", status_code=202)
    def commander(requete: Request, vehicule_id: SonVehicule, choix: CommandeChoisie) -> CommandeDemandee:
        """Appel de phares ou klaxon, et rien d'autre (ENF-05). Le résultat se lit ensuite à l'adresse ci-dessus."""
        return CommandeDemandee(numero=comptes.commander(requete.state.jeton, vehicule_id, choix.commande))

    # Toujours la France entière : demander une station en particulier dirait où était la voiture

    @api.get("/api/prix/stations")
    def stations() -> Response:
        return prix_ranges(prix / "stations.json.gz")

    @api.get("/api/prix/{jour}/{carburant}")
    def prix_du_jour(jour: date, carburant: Carburant) -> Response:
        return prix_ranges(fichier_du_jour(prix, jour, carburant))

    if carte.is_dir():
        api.mount("/carte", StaticFiles(directory=carte))
    if (site / "index.html").exists():
        api.mount("/", StaticFiles(directory=site, html=True))
    else:

        @api.get("/")
        def site_absent() -> PlainTextResponse:
            return PlainTextResponse(f"Le site n'est pas construit : {CONSTRUIRE}, puis relancez Rétro.", 503)

    return api


def signaler_les_manques() -> None:
    """Prévient au lancement si le site ou le fond de carte n'est pas prêt."""
    page = PAGES / "index.html"
    if not page.exists():
        journal.warning("Le site n'est pas construit : %s, puis relancez Rétro.", CONSTRUIRE)
    elif any(f.exists() and f.stat().st_mtime > page.stat().st_mtime for f in (DOSSIER_SITE / "src").rglob("*")):
        journal.warning("Le site a changé depuis sa construction : pour voir la dernière version, %s.", CONSTRUIRE)
    if not (CARTE / "fond.pmtiles").exists():
        journal.warning("Fond de carte absent : docs/guide.md explique comment le télécharger avec outils/carte.sh.")


def servir(reglages: Reglages, collecte: Callable[[asyncio.Event], Coroutine[Any, Any, None]] | None = None) -> int:
    """Ouvre le site et l'API jusqu'à Ctrl+C, avec la collecte si elle est fournie : l'un ne tourne pas sans l'autre."""
    # Port réservé avant tout : si Rétro est déjà lancé, une seconde collecte doublerait les appels à Renault (ENF-10)
    try:
        prise = socket.create_server((reglages.adresse, reglages.port))
    except OSError:
        journal.error(
            "Le port %d n'est pas disponible : Rétro est peut-être déjà lancé. Sinon, choisissez-en un autre avec RETRO_PORT.",
            reglages.port,
        )
        return 1
    tache: asyncio.Task[None] | None = None

    @asynccontextmanager
    async def vie(_: FastAPI) -> AsyncIterator[None]:
        nonlocal tache
        arret = asyncio.Event()
        if collecte:
            tache = asyncio.create_task(collecte(arret))
            # En cas de panne, le site s'arrête aussi, au lieu d'afficher des données qui ne bougent plus
            tache.add_done_callback(lambda _: setattr(serveur, "should_exit", True))
        yield
        arret.set()
        if tache:
            await asyncio.wait({tache}, timeout=DELAI_ARRET)
            tache.cancel()  # sans effet si elle est terminée
            await asyncio.wait({tache})
        journal.info("Rétro est arrêté")

    try:
        api = creer_api(reglages.base, reglages.origine, vie=vie, mentions=reglages.mentions)
    except (sqlite3.DatabaseError, OSError) as exc:
        journal.error("La base %s ne peut pas être ouverte : %s", reglages.base, exc)
        return 1
    serveur = uvicorn.Server(
        uvicorn.Config(
            api,
            log_config=None,
            log_level="warning",
            access_log=False,
            server_header=False,
            forwarded_allow_ips=reglages.proxy or "127.0.0.1",
            timeout_graceful_shutdown=DELAI_ARRET,
        )
    )
    journal.info("Rétro est ouvert sur %s (Ctrl+C pour l'arrêter)", reglages.origine)
    signaler_les_manques()
    if reglages.origine.startswith("https://") and not all(astuple(reglages.mentions)):
        journal.warning(
            "Le site ne dit pas qui répond des données : réglez RETRO_RESPONSABLE, RETRO_CONTACT et RETRO_HEBERGEUR avant d'inviter quelqu'un."
        )
    if reglages.origine.startswith("https://") and not reglages.proxy:
        journal.warning("RETRO_PROXY n'est pas réglé : les essais de tous les visiteurs risquent d'être comptés ensemble (voir docs/guide.md).")
    try:
        serveur.run(sockets=[prise])
    except KeyboardInterrupt:
        pass  # Ctrl+C : uvicorn a déjà tout fermé
    if tache and not tache.cancelled() and (panne := tache.exception()):
        journal.error("La collecte s'est arrêtée sur une erreur imprévue", exc_info=panne)
        return 1
    return 0


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("renault_api").setLevel(logging.ERROR)  # comme dans le collecteur
    try:
        reglages = Reglages.depuis_environnement()
    except ValueError as exc:
        journal.error("%s", exc)
        return 1
    return servir(reglages)


if __name__ == "__main__":
    sys.exit(main())
