"""API de lecture des relevés, réservée à cet ordinateur (jalon J1).

    uv run python -m retro.api

Il n'y a pas encore de comptes : l'API n'écoute que sur 127.0.0.1. Elle ouvre
la base en lecture seule et ne renvoie ni VIN ni accès My Renault.
"""

import logging
import sqlite3
import sys
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi import Path as DansAdresse
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, ConfigDict
from pydantic.alias_generators import to_camel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from retro.reglages import Reglages

journal = logging.getLogger("retro.api")

ADRESSE = "127.0.0.1"
# Refuser les autres noms empêche un site malveillant d'atteindre l'API
# en faisant pointer son propre domaine vers cet ordinateur (DNS rebinding)
HOTES = [ADRESSE, "localhost"]
# Plus grand entier que SQLite sait stocker
ID_MAXIMUM = 2**63 - 1


class Modele(BaseModel):
    """Réponse de l'API, en camelCase comme les types du site (site/src/donnees/types.ts)."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class Vehicule(Modele):
    id: int
    modele: str | None
    connecte: bool  # False si le véhicule n'a jamais transmis de données (EF-42)


class Position(Modele):
    latitude: float
    longitude: float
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


class Releve(Modele):
    """Ce que le véhicule a transmis pendant une période ; None pour ce qui n'a pas pu être lu."""

    depuis: datetime
    jusqua: datetime
    kilometrage: float | None
    position: Position | None


def lire_base(requete: Request) -> Iterator[sqlite3.Connection]:
    chemin: Path = requete.app.state.base
    uri = f"{chemin.resolve().as_uri()}?mode=ro"
    # Les routes synchrones tournent dans plusieurs fils d'exécution, d'où check_same_thread
    with closing(sqlite3.connect(uri, uri=True, timeout=2, check_same_thread=False)) as cnx:
        cnx.row_factory = sqlite3.Row
        yield cnx


Lecture = Annotated[sqlite3.Connection, Depends(lire_base)]


def verifier_vehicule(vehicule_id: Annotated[int, DansAdresse(ge=1, le=ID_MAXIMUM)], cnx: Lecture) -> int:
    if not cnx.execute("SELECT 1 FROM vehicules WHERE id = ?", (vehicule_id,)).fetchone():
        raise HTTPException(404, "Véhicule inconnu")
    return vehicule_id


VehiculeConnu = Annotated[int, Depends(verifier_vehicule)]


def lire_date(texte: str | None) -> datetime | None:
    """Date fournie par le véhicule ; None si elle est absente, illisible ou sans fuseau horaire."""
    try:
        date = datetime.fromisoformat(texte or "")
    except ValueError:
        return None
    return date if date.tzinfo else None


def lire_position(ligne: sqlite3.Row) -> Position | None:
    if ligne["latitude"] is None or ligne["longitude"] is None:
        return None
    return Position(
        latitude=ligne["latitude"], longitude=ligne["longitude"], transmise_le=lire_date(ligne["position_le"])
    )


def en_utc(date: datetime) -> str:
    """Même écriture que le collecteur, pour comparer les dates dans la base."""
    try:
        return date.astimezone(UTC).isoformat(timespec="seconds")
    except OverflowError:
        raise HTTPException(422, "Date hors limites") from None


def creer_api(base: Path) -> FastAPI:
    # Pas de documentation interactive : elle charge ses scripts chez un tiers (ENF-36)
    api = FastAPI(title="Rétro", docs_url=None, redoc_url=None, openapi_url=None)
    api.state.base = base
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=HOTES)

    @api.middleware("http")
    async def proteger_reponse(requete: Request, suite) -> Response:
        reponse = await suite(requete)
        reponse.headers["Cache-Control"] = "no-store"
        reponse.headers["X-Content-Type-Options"] = "nosniff"
        reponse.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        return reponse

    @api.exception_handler(sqlite3.DatabaseError)
    async def base_illisible(requete: Request, exc: sqlite3.DatabaseError) -> JSONResponse:
        journal.warning("Base illisible : %s", exc)
        return JSONResponse({"detail": "Base des relevés absente ou illisible : le collecteur a-t-il déjà été lancé ?"}, 503)

    @api.get("/api/vehicules")
    def vehicules(cnx: Lecture) -> list[Vehicule]:
        lignes = cnx.execute(
            "SELECT id, modele, EXISTS (SELECT 1 FROM releves WHERE vehicule_id = vehicules.id) AS connecte "
            "FROM vehicules ORDER BY connecte DESC, id"
        )
        return [Vehicule(**ligne) for ligne in lignes]

    @api.get("/api/vehicules/{vehicule_id}/etat")
    def etat(vehicule_id: VehiculeConnu, cnx: Lecture) -> Etat | None:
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
            "SELECT latitude, longitude, position_le FROM releves "
            "WHERE vehicule_id = ? AND latitude IS NOT NULL AND longitude IS NOT NULL ORDER BY id DESC LIMIT 1",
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
    def kilometrage(vehicule_id: VehiculeConnu, cnx: Lecture) -> list[PalierKilometrage]:
        lignes = cnx.execute(
            "SELECT kilometrage, MIN(horodatage) AS depuis, MAX(verifie_le) AS jusqua FROM releves "
            "WHERE vehicule_id = ? AND kilometrage IS NOT NULL GROUP BY kilometrage ORDER BY depuis",
            (vehicule_id,),
        )
        return [PalierKilometrage(**ligne) for ligne in lignes]

    @api.get("/api/vehicules/{vehicule_id}/releves")
    def releves(
        vehicule_id: VehiculeConnu, cnx: Lecture, depuis: AwareDatetime, jusqua: AwareDatetime | None = None
    ) -> list[Releve]:
        """Relevés d'une période, du plus ancien au plus récent.

        Le dernier relevé d'avant la période est inclus : il indique d'où part le premier trajet.
        """
        debut = en_utc(depuis)
        fin = en_utc(jusqua) if jusqua else "9999"
        lignes = cnx.execute(
            "SELECT horodatage, verifie_le, kilometrage, latitude, longitude, position_le FROM releves "
            "WHERE vehicule_id = :vehicule AND horodatage <= :fin AND horodatage >= COALESCE("
            "(SELECT MAX(horodatage) FROM releves WHERE vehicule_id = :vehicule AND horodatage <= :debut), :debut) "
            "ORDER BY horodatage, id",
            {"vehicule": vehicule_id, "debut": debut, "fin": fin},
        )
        return [
            Releve(
                depuis=ligne["horodatage"],
                jusqua=ligne["verifie_le"],
                kilometrage=ligne["kilometrage"],
                position=lire_position(ligne),
            )
            for ligne in lignes
        ]

    return api


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        reglages = Reglages.depuis_environnement()
    except ValueError as exc:
        journal.error("%s", exc)
        return 1
    uvicorn.run(creer_api(reglages.base), host=ADRESSE, port=reglages.port, server_header=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
