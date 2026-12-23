"""Accès au site : inscription, connexion, gestion du compte, et refus de tout le reste sans session (ENF-01)."""

import logging
import sqlite3
from base64 import urlsafe_b64decode
from collections.abc import Callable
from functools import partial
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi import Path as DansAdresse
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import AfterValidator, BaseModel, Field, StringConstraints, field_validator
from starlette.concurrency import run_in_threadpool

from retro.base import ID_MAXIMUM
from retro.comptes import DUREE_SESSION, NOMBRE_DE_CODES, Comptes, Session
from retro.defis import DUREE_DEFI, Refus

journal = logging.getLogger("retro.acces")

# Seules adresses ouvertes sans session, avec les fichiers du site dans /assets/.
# Une nouvelle adresse est donc protégée d'office, y compris celles du fond de carte, qui révèle une région.
PUBLIQUES = {
    "/",
    "/api/session",
    "/api/inscription",
    "/api/inscription/options",
    "/api/connexion",
    "/api/connexion/options",
    "/api/recuperation",
    "/api/recuperation/options",
}
SANS_EFFET = {"GET", "HEAD", "OPTIONS"}


def connectee(requete: Request) -> Session:
    """Session vérifiée par `garder`, avec le compte à qui répondre."""
    return requete.state.session


Connectee = Annotated[Session, Depends(connectee)]
Numero = Annotated[int, DansAdresse(ge=1, le=ID_MAXIMUM)]
# Ce que le navigateur tire d'un code de récupération : 32 octets, en base64 pour les adresses
Preuve = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{43}$"), AfterValidator(lambda p: urlsafe_b64decode(p + "="))]


class CodePresente(BaseModel):
    preuve: Preuve


class NouveauxCodes(BaseModel):
    preuves: Annotated[list[Preuve], Field(min_length=NOMBRE_DE_CODES, max_length=NOMBRE_DE_CODES)]

    @field_validator("preuves")
    @classmethod
    def distinctes(cls, preuves: list[bytes]) -> list[bytes]:
        if len(set(preuves)) != len(preuves):
            raise ValueError("codes en double")
        return preuves


class NomChoisi(BaseModel):
    nom: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]


def proteger(api: FastAPI, comptes: Comptes) -> None:
    # Sur http://localhost, Safari ignore les cookies « __Host- », et ses anciennes versions les cookies « Secure »
    securise = comptes.origine.startswith("https://")
    # « __Host- » empêche un sous-domaine d'imposer son cookie
    prefixe = "__Host-" if securise else ""
    COOKIE_SESSION, COOKIE_DEFI = f"{prefixe}retro-session", f"{prefixe}retro-defi"

    def poser(reponse: Response, nom: str, jeton: str, duree: int) -> None:
        reponse.set_cookie(nom, jeton, max_age=duree, path="/", secure=securise, httponly=True, samesite="strict")

    def retirer(reponse: Response, nom: str) -> None:
        reponse.delete_cookie(nom, path="/", secure=securise, httponly=True, samesite="strict")

    @api.middleware("http")
    async def garder(requete: Request, suite) -> Response:
        # Les passkeys ne fonctionnent pas sur une adresse IP : une seule adresse, celle du site
        if requete.url.hostname != comptes.domaine:
            return RedirectResponse(f"{comptes.origine}/", 303)
        # Un autre site ouvert dans le même navigateur pourrait envoyer des demandes à notre place (CSRF)
        if requete.method not in SANS_EFFET and requete.headers.get("origin") != comptes.origine:
            return JSONResponse({"detail": "Demande envoyée par un autre site"}, 403)
        chemin = requete.scope["path"]
        if chemin not in PUBLIQUES and not chemin.startswith("/assets/"):
            try:
                session = await run_in_threadpool(comptes.session, requete.cookies.get(COOKIE_SESSION))
            except sqlite3.DatabaseError as exc:
                journal.warning("Base illisible : %s", exc)
                return JSONResponse({"detail": "Base illisible"}, 500)
            if session is None:
                return JSONResponse({"detail": "Connectez-vous"}, 401)
            requete.state.session = session
        return await suite(requete)

    @api.exception_handler(Refus)
    async def refuser(_: Request, refus: Refus) -> JSONResponse:
        return JSONResponse({"detail": str(refus)}, refus.statut)

    routes = APIRouter(prefix="/api")

    def commencer(reponse: Response, demande: tuple[str, dict[str, Any]]) -> dict[str, Any]:
        """Options à donner à l'appareil ; le jeton de la demande reste dans un cookie."""
        jeton, options = demande
        poser(reponse, COOKIE_DEFI, jeton, DUREE_DEFI)
        return options

    def terminer[T](requete: Request, etape: Callable[[str | None, dict[str, Any]], T], passkey: dict[str, Any]) -> T:
        try:
            return etape(requete.cookies.get(COOKIE_DEFI), passkey)
        except (Refus, sqlite3.DatabaseError):
            raise  # déjà expliqué, ou panne de la base sans rapport avec la passkey
        except Exception as exc:
            # La bibliothèque laisse passer toutes sortes d'erreurs quand la réponse est malformée
            journal.warning("Passkey refusée (%s)", type(exc).__name__)
            raise HTTPException(400, "Cette passkey n'a pas pu être vérifiée. Réessayez.") from None

    def connecter(requete: Request, reponse: Response, jeton: str) -> None:
        comptes.fermer_session(requete.cookies.get(COOKIE_SESSION))  # la nouvelle session remplace l'ancienne
        poser(reponse, COOKIE_SESSION, jeton, DUREE_SESSION)
        retirer(reponse, COOKIE_DEFI)

    # Sans session

    @routes.get("/session")
    def session(requete: Request) -> dict[str, bool]:
        ouverte = comptes.session(requete.cookies.get(COOKIE_SESSION))
        compte = comptes.compte(ouverte) if ouverte else None
        return {
            "connecte": compte is not None,
            "sansCodes": compte is not None and not (compte["codesRestants"] and compte["codesGardes"]),
        }

    @routes.delete("/session", status_code=204)
    def deconnecter(requete: Request, reponse: Response) -> None:
        comptes.fermer_session(requete.cookies.get(COOKIE_SESSION))
        retirer(reponse, COOKIE_SESSION)

    @routes.post("/inscription/options")
    def commencer_inscription(reponse: Response) -> dict[str, Any]:
        return commencer(reponse, comptes.commencer_inscription())

    @routes.post("/inscription", status_code=204)
    def terminer_inscription(requete: Request, reponse: Response, passkey: dict[str, Any]) -> None:
        connecter(requete, reponse, terminer(requete, comptes.terminer_inscription, passkey))

    @routes.post("/connexion/options")
    def commencer_connexion(requete: Request, reponse: Response) -> dict[str, Any]:
        return commencer(reponse, comptes.commencer_connexion(comptes.session(requete.cookies.get(COOKIE_SESSION))))

    @routes.post("/connexion", status_code=204)
    def terminer_connexion(requete: Request, reponse: Response, passkey: dict[str, Any]) -> None:
        connecter(requete, reponse, terminer(requete, comptes.terminer_connexion, passkey))

    @routes.post("/recuperation/options")
    def commencer_recuperation(requete: Request, reponse: Response, code: CodePresente) -> dict[str, Any]:
        adresse = requete.client.host if requete.client else ""
        return commencer(reponse, comptes.commencer_recuperation(code.preuve, adresse))

    @routes.post("/recuperation", status_code=204)
    def terminer_recuperation(requete: Request, reponse: Response, passkey: dict[str, Any]) -> None:
        connecter(requete, reponse, terminer(requete, comptes.terminer_recuperation, passkey))

    # Avec une session. Comptes la revérifie avant chaque changement, et demande une passkey vérifiée il y a peu.

    @routes.get("/compte")
    def compte(session: Connectee) -> dict[str, Any]:
        return comptes.compte(session)

    @routes.post("/passkeys/options")
    def commencer_ajout(requete: Request, reponse: Response) -> dict[str, Any]:
        return commencer(reponse, comptes.commencer_ajout(requete.cookies.get(COOKIE_SESSION)))

    @routes.post("/passkeys", status_code=204)
    def terminer_ajout(requete: Request, reponse: Response, passkey: dict[str, Any]) -> None:
        terminer(requete, partial(comptes.terminer_ajout, requete.cookies.get(COOKIE_SESSION)), passkey)
        retirer(reponse, COOKIE_DEFI)

    @routes.patch("/passkeys/{passkey}", status_code=204)
    def renommer_passkey(requete: Request, passkey: Numero, choix: NomChoisi) -> None:
        comptes.renommer_passkey(requete.cookies.get(COOKIE_SESSION), passkey, choix.nom)

    @routes.delete("/passkeys/{passkey}", status_code=204)
    def supprimer_passkey(requete: Request, passkey: Numero) -> None:
        comptes.supprimer_passkey(requete.cookies.get(COOKIE_SESSION), passkey)

    @routes.put("/codes", status_code=204)
    def remplacer_codes(requete: Request, codes: NouveauxCodes) -> None:
        comptes.remplacer_codes(requete.cookies.get(COOKIE_SESSION), codes.preuves)

    @routes.post("/codes/gardes", status_code=204)
    def garder_codes(requete: Request, code: CodePresente) -> None:
        comptes.garder_codes(requete.cookies.get(COOKIE_SESSION), code.preuve)

    api.include_router(routes)
