"""Accès au site : inscription, connexion, et refus de tout le reste sans session (ENF-01)."""

import logging
import sqlite3
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from retro.comptes import DUREE_DEFI, DUREE_SESSION, Comptes, Refus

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
}
SANS_EFFET = {"GET", "HEAD", "OPTIONS"}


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
                utilisateur = await run_in_threadpool(comptes.utilisateur, requete.cookies.get(COOKIE_SESSION))
            except sqlite3.DatabaseError as exc:
                journal.warning("Base illisible : %s", exc)
                return JSONResponse({"detail": "Base illisible"}, 500)
            if utilisateur is None:
                return JSONResponse({"detail": "Connectez-vous"}, 401)
        return await suite(requete)

    routes = APIRouter(prefix="/api")

    @routes.get("/session")
    def session(requete: Request) -> dict[str, bool]:
        return {
            "connecte": comptes.utilisateur(requete.cookies.get(COOKIE_SESSION)) is not None,
            "inscriptionOuverte": comptes.inscription_ouverte(),
        }

    @routes.delete("/session", status_code=204)
    def deconnecter(requete: Request, reponse: Response) -> None:
        comptes.fermer_session(requete.cookies.get(COOKIE_SESSION))
        retirer(reponse, COOKIE_SESSION)

    def commencer(reponse: Response, etape: Callable[[], tuple[str, dict[str, Any]]]) -> dict[str, Any]:
        try:
            jeton, options = etape()
        except Refus as exc:
            raise HTTPException(403, str(exc)) from None
        poser(reponse, COOKIE_DEFI, jeton, DUREE_DEFI)
        return options

    def terminer(
        requete: Request, etape: Callable[[str | None, dict[str, Any]], str], passkey: dict[str, Any]
    ) -> Response:
        try:
            jeton = etape(requete.cookies.get(COOKIE_DEFI), passkey)
        except Refus as exc:
            reponse: Response = JSONResponse({"detail": str(exc)}, 403)
        except sqlite3.DatabaseError:
            raise  # panne de la base, sans rapport avec la passkey
        except Exception as exc:
            # La bibliothèque laisse passer toutes sortes d'erreurs quand la réponse est malformée
            journal.warning("Passkey refusée (%s)", type(exc).__name__)
            reponse = JSONResponse({"detail": "Cette passkey n'a pas pu être vérifiée. Réessayez."}, 400)
        else:
            comptes.fermer_session(requete.cookies.get(COOKIE_SESSION))  # la nouvelle session remplace l'ancienne
            reponse = Response(status_code=204)
            poser(reponse, COOKIE_SESSION, jeton, DUREE_SESSION)
        retirer(reponse, COOKIE_DEFI)
        return reponse

    @routes.post("/inscription/options")
    def commencer_inscription(reponse: Response) -> dict[str, Any]:
        return commencer(reponse, comptes.commencer_inscription)

    @routes.post("/inscription", status_code=204)
    def terminer_inscription(requete: Request, passkey: dict[str, Any]) -> Response:
        return terminer(requete, comptes.terminer_inscription, passkey)

    @routes.post("/connexion/options")
    def commencer_connexion(reponse: Response) -> dict[str, Any]:
        return commencer(reponse, comptes.commencer_connexion)

    @routes.post("/connexion", status_code=204)
    def terminer_connexion(requete: Request, passkey: dict[str, Any]) -> Response:
        return terminer(requete, comptes.terminer_connexion, passkey)

    api.include_router(routes)
