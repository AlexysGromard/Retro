"""Accès au site : inscription, connexion, gestion du compte, et refus de tout le reste sans session (ENF-01)."""

import logging
import sqlite3
from base64 import urlsafe_b64decode
from collections.abc import Callable
from functools import partial
from ipaddress import IPv6Address, IPv6Network, ip_address
from typing import Annotated, Any, Literal

from anyio import from_thread
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi import Path as DansAdresse
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr, StringConstraints, field_validator
from starlette.concurrency import run_in_threadpool

from retro.base import ID_MAXIMUM
from retro.comptes import DUREE_SESSION, NOMBRE_DE_CODES, Comptes, Session
from retro.connexion import Connexions
from retro.defis import DUREE_DEFI, Refus
from retro.positions import TAILLE_CORRECTION, TAILLE_ENVELOPPE, Protection, lire_cle

journal = logging.getLogger("retro.acces")

# Contenu de site/public, sans le fond de carte : le logo et de quoi installer l'application
FICHIERS_PUBLICS = {
    "/logo.svg",
    "/application.webmanifest",
    "/sw.js",
    "/hors-ligne.html",
    "/hors-ligne.css",
    "/icones/apple-180.png",
    "/icones/icone-192.png",
    "/icones/icone-512.png",
    "/icones/android-512.png",
    "/captures/voiture.webp",
    "/captures/trajets.webp",
    "/captures/ordinateur.webp",
}
# Seules adresses ouvertes sans session, avec les fichiers du site dans /assets/.
# Une nouvelle adresse est donc protégée d'office, y compris celles du fond de carte, qui révèle une région.
PUBLIQUES = FICHIERS_PUBLICS | {
    "/",
    "/api/mentions",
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


def visiteur(requete: Request, prefixe: int = 64) -> str:
    """Adresse à laquelle compter les essais. Un abonné choisit librement la seconde moitié de son adresse IPv6."""
    adresse = requete.client.host if requete.client else ""
    try:
        ip = ip_address(adresse)
    except ValueError:
        return adresse
    if isinstance(ip, IPv6Address):
        return str(ip.ipv4_mapped or IPv6Network((int(ip), prefixe), strict=False))
    return str(ip)


def octets(texte: str) -> bytes:
    return urlsafe_b64decode(texte + "=" * (-len(texte) % 4))


def cle_publique(texte: str) -> bytes:
    lire_cle(publique := octets(texte))  # refuse un point hors de la courbe
    return publique


def enveloppe(texte: str) -> bytes:
    if len(contenu := octets(texte)) != TAILLE_ENVELOPPE:
        raise ValueError("enveloppe de taille inattendue")
    return contenu


def correction(texte: str) -> bytes:
    if len(contenu := octets(texte)) != TAILLE_CORRECTION:
        raise ValueError("correction de taille inattendue")
    return contenu


# En base64 pour les adresses, comme tout ce qui concerne les passkeys
EnBase64 = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]+$", max_length=1500)]
# Ce que le navigateur tire d'un code de récupération : 32 octets
Preuve = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{43}$"), AfterValidator(octets)]
ClePublique = Annotated[EnBase64, AfterValidator(cle_publique)]
Enveloppe = Annotated[EnBase64, AfterValidator(enveloppe)]
CorrectionChiffree = Annotated[EnBase64, AfterValidator(correction)]


class ClePositions(BaseModel):
    """Clé créée par le navigateur (retro/positions.py)."""

    publique: ClePublique
    enveloppe: Enveloppe

    def protection(self) -> Protection:
        return Protection(self.publique, self.enveloppe)


class CleDeLaPasskey(ClePositions):
    passkey: Annotated[EnBase64, AfterValidator(octets)]  # celle qui ouvre l'enveloppe


class NouvellePasskey(BaseModel):
    """Réponse de l'appareil, telle quelle, et de quoi ouvrir les positions avec cette passkey si elle en est capable."""

    model_config = ConfigDict(extra="allow")
    cle: ClePositions | None = None


class CodePresente(BaseModel):
    preuve: Preuve


class NouveauxCodes(BaseModel):
    preuves: Annotated[list[Preuve], Field(min_length=NOMBRE_DE_CODES, max_length=NOMBRE_DE_CODES)]
    # Vides si le compte n'a pas de clé, ou si ce navigateur n'a pas pu l'ouvrir
    publique: ClePublique | None = None
    enveloppes: Annotated[list[Enveloppe], Field(min_length=NOMBRE_DE_CODES, max_length=NOMBRE_DE_CODES)] | None = None

    @field_validator("preuves")
    @classmethod
    def distinctes(cls, preuves: list[bytes]) -> list[bytes]:
        if len(set(preuves)) != len(preuves):
            raise ValueError("codes en double")
        return preuves


NumerosDePasskeys = Annotated[list[Annotated[int, Field(ge=1, le=ID_MAXIMUM)]], Field(max_length=100)]


class PasskeysVerifiees(BaseModel):
    compte: str  # identifiant affiché
    # Toutes celles qui étaient affichées, dans l'une ou l'autre liste
    perdues: NumerosDePasskeys
    gardees: NumerosDePasskeys


class NomChoisi(BaseModel):
    nom: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]


class Identifiants(BaseModel):
    # Sans caractère invisible ou déguisé, qui ferait compter à part les essais sur un même compte
    identifiant: Annotated[str, StringConstraints(strip_whitespace=True, max_length=254, pattern=r"^[!-~]+$")]
    mot_de_passe: Annotated[SecretStr, Field(alias="motDePasse", min_length=1, max_length=256)]


class AdresseChoisie(BaseModel):
    numero: Annotated[int, Field(ge=0, lt=100)]


class CodeRecu(BaseModel):
    code: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[0-9A-Za-z]{4,12}$")]


class VoituresChoisies(BaseModel):
    compte: str  # identifiant affiché
    vehicules: Annotated[list[Annotated[int, Field(ge=1, le=ID_MAXIMUM)]], Field(max_length=100)]


class Depart(BaseModel):
    compte: str  # identifiant affiché
    # Demander aussi à Renault de fermer les sessions, y compris celle de l'application du téléphone
    fermer_sessions: Annotated[bool, Field(alias="fermerSessions")]


class DureeChoisie(BaseModel):
    compte: str  # identifiant affiché
    affichee: int  # durée affichée
    mois: Literal[1, 3, 6, 12, 24]


def codes_utiles(compte: dict[str, Any]) -> bool:
    """Un code créé avant la clé rouvre le compte, mais pas ses positions. À remplacer si la passkey, elle, les ouvre."""
    return compte["codesRestants"] > 0 and (compte["positions"] != "protegees" or compte["codesOuvrentPositions"])


def proteger(api: FastAPI, comptes: Comptes, connexions: Connexions) -> None:
    # Sur http://localhost, Safari ignore les cookies « __Host- », et ses anciennes versions les cookies « Secure »
    securise = comptes.origine.startswith("https://")
    # « __Host- » empêche un sous-domaine d'imposer son cookie
    prefixe = "__Host-" if securise else ""
    COOKIE_SESSION, COOKIE_DEFI = f"{prefixe}retro-session", f"{prefixe}retro-defi"

    def poser(reponse: Response, nom: str, jeton: str, duree: int) -> None:
        reponse.set_cookie(nom, jeton, max_age=duree, path="/", secure=securise, httponly=True, samesite="strict")

    def retirer(reponse: Response, nom: str) -> None:
        reponse.delete_cookie(nom, path="/", secure=securise, httponly=True, samesite="strict")

    def oublier(reponse: Response) -> None:
        """Fin de la session : le navigateur efface aussi la clé des positions et ce qu'il gardait du site.

        Pas "cache" : Chrome peut mettre plus de 10 secondes à le vider, et aucune donnée n'y est (no-store).
        """
        retirer(reponse, COOKIE_SESSION)
        reponse.headers["Clear-Site-Data"] = '"storage"'

    @api.middleware("http")
    async def garder(requete: Request, suite) -> Response:
        # Les passkeys ne fonctionnent pas sur une adresse IP : une seule adresse, celle du site
        if requete.url.hostname != comptes.domaine:
            return RedirectResponse(f"{comptes.origine}/", 303)
        # Un autre site ouvert dans le même navigateur pourrait envoyer des demandes à notre place (CSRF)
        if requete.method not in SANS_EFFET and requete.headers.get("origin") != comptes.origine:
            return JSONResponse({"detail": "Demande envoyée par un autre site"}, 403)
        chemin = requete.scope["path"]
        if chemin not in PUBLIQUES and (not chemin.startswith("/assets/") or ".." in chemin):
            try:
                session = await run_in_threadpool(comptes.session, requete.cookies.get(COOKIE_SESSION))
            except sqlite3.DatabaseError as exc:
                journal.warning("Base illisible : %s", exc)
                return JSONResponse({"detail": "Base illisible"}, 500)
            if session is None:
                return JSONResponse({"detail": "Connectez-vous"}, 401)
            requete.state.session, requete.state.jeton = session, requete.cookies.get(COOKIE_SESSION)
        return await suite(requete)

    @api.exception_handler(Refus)
    async def refuser(_: Request, refus: Refus) -> JSONResponse:
        return JSONResponse({"detail": str(refus)}, refus.statut)

    @api.exception_handler(RequestValidationError)
    async def refuser_demande(_: Request, erreur: RequestValidationError) -> JSONResponse:
        """La réponse habituelle recopie ce qui a été reçu, donc parfois un mot de passe."""
        return JSONResponse({"detail": "Demande incorrecte"}, 422)

    routes = APIRouter(prefix="/api")

    def freiner(requete: Request) -> None:
        # Certains fournisseurs donnent à un seul client jusqu'à 65 536 réseaux IPv6 : ils ont aussi une limite commune
        compteurs = [(comptes.demandes, visiteur(requete)), (comptes.demandes_reseau, visiteur(requete, prefixe=48))]
        for compteur, cle in compteurs:
            compteur.verifier(cle)
        for compteur, cle in compteurs:
            compteur.noter(cle)

    # Chaque demande occupe la mémoire jusqu'à la réponse de l'appareil
    frein = [Depends(freiner)]

    def commencer(reponse: Response, demande: tuple[str, dict[str, Any]]) -> dict[str, Any]:
        """Options à donner à l'appareil ; le jeton de la demande reste dans un cookie."""
        jeton, options = demande
        poser(reponse, COOKIE_DEFI, jeton, DUREE_DEFI)
        return options

    def creer[T](requete: Request, etape: Callable[..., T], passkey: NouvellePasskey) -> T:
        protection = passkey.cle and passkey.cle.protection()
        return terminer(requete, partial(etape, cle_positions=protection), passkey.model_extra or {})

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
        ancien = requete.cookies.get(COOKIE_SESSION)
        avant, apres = comptes.session(ancien), comptes.session(jeton)
        comptes.fermer_session(ancien)  # la nouvelle session remplace l'ancienne
        if avant and (apres is None or apres.utilisateur != avant.utilisateur):
            from_thread.run(connexions.abandonner, avant.utilisateur)  # un mot de passe My Renault peut être en mémoire
        poser(reponse, COOKIE_SESSION, jeton, DUREE_SESSION)
        retirer(reponse, COOKIE_DEFI)

    # Sans session

    @routes.get("/session")
    def session(requete: Request) -> dict[str, Any]:
        ouverte = comptes.session(requete.cookies.get(COOKIE_SESSION))
        compte = comptes.compte(ouverte) if ouverte else None
        return {
            "connecte": compte is not None,
            "sansCodes": compte is not None and not (codes_utiles(compte) and compte["codesGardes"]),
            "aVerifier": compte is not None and compte["aVerifier"],
            "positions": compte and compte["positions"],
            "renault": connexions.statut(ouverte.utilisateur) if ouverte else None,
        }

    @routes.delete("/session", status_code=204)
    async def deconnecter(requete: Request, reponse: Response) -> None:
        jeton = requete.cookies.get(COOKIE_SESSION)
        ouverte = await run_in_threadpool(comptes.session, jeton)
        try:
            await run_in_threadpool(comptes.fermer_session, jeton)
        finally:
            if ouverte:
                await connexions.abandonner(ouverte.utilisateur)  # un mot de passe My Renault peut être en mémoire
        oublier(reponse)

    @routes.post("/inscription/options", dependencies=frein)
    def commencer_inscription(reponse: Response) -> dict[str, Any]:
        return commencer(reponse, comptes.commencer_inscription())

    @routes.post("/inscription", status_code=204)
    def terminer_inscription(requete: Request, reponse: Response, passkey: NouvellePasskey) -> None:
        connecter(requete, reponse, creer(requete, comptes.terminer_inscription, passkey))

    @routes.post("/connexion/options", dependencies=frein)
    def commencer_connexion(requete: Request, reponse: Response) -> dict[str, Any]:
        return commencer(reponse, comptes.commencer_connexion(comptes.session(requete.cookies.get(COOKIE_SESSION))))

    @routes.post("/connexion", status_code=204)
    def terminer_connexion(requete: Request, reponse: Response, passkey: dict[str, Any]) -> None:
        connecter(requete, reponse, terminer(requete, comptes.terminer_connexion, passkey))

    @routes.post("/recuperation/options", dependencies=frein)
    def commencer_recuperation(requete: Request, reponse: Response, code: CodePresente) -> dict[str, Any]:
        return commencer(reponse, comptes.commencer_recuperation(code.preuve, visiteur(requete)))

    @routes.post("/recuperation", status_code=204)
    def terminer_recuperation(requete: Request, reponse: Response, passkey: NouvellePasskey) -> None:
        connecter(requete, reponse, creer(requete, comptes.terminer_recuperation, passkey))

    # Avec une session. Comptes la revérifie avant chaque changement, et demande une passkey vérifiée il y a peu.

    @routes.get("/compte")
    def compte(session: Connectee) -> dict[str, Any]:
        return comptes.compte(session)

    @routes.put("/compte/conservation", status_code=204)
    def choisir_duree(requete: Request, choix: DureeChoisie) -> None:
        comptes.choisir_duree(requete.cookies.get(COOKIE_SESSION), choix.mois, attendu=choix.compte, affichee=choix.affichee)

    @routes.post("/passkeys/options", dependencies=frein)
    def commencer_ajout(requete: Request, reponse: Response) -> dict[str, Any]:
        return commencer(reponse, comptes.commencer_ajout(requete.cookies.get(COOKIE_SESSION)))

    @routes.post("/passkeys", status_code=204)
    def terminer_ajout(requete: Request, reponse: Response, passkey: NouvellePasskey) -> None:
        creer(requete, partial(comptes.terminer_ajout, requete.cookies.get(COOKIE_SESSION)), passkey)
        retirer(reponse, COOKIE_DEFI)

    @routes.patch("/passkeys/{passkey}", status_code=204)
    def renommer_passkey(requete: Request, passkey: Numero, choix: NomChoisi) -> None:
        comptes.renommer_passkey(requete.cookies.get(COOKIE_SESSION), passkey, choix.nom)

    @routes.delete("/passkeys/{passkey}", status_code=204)
    def supprimer_passkey(requete: Request, passkey: Numero) -> None:
        comptes.supprimer_passkey(requete.cookies.get(COOKIE_SESSION), passkey)

    @routes.post("/passkeys/verification", status_code=204)
    def verifier_passkeys(requete: Request, choix: PasskeysVerifiees) -> None:
        comptes.verifier_passkeys(requete.cookies.get(COOKIE_SESSION), choix.perdues, choix.gardees, attendu=choix.compte)

    @routes.put("/codes", status_code=204)
    def remplacer_codes(requete: Request, codes: NouveauxCodes) -> None:
        comptes.remplacer_codes(requete.cookies.get(COOKIE_SESSION), codes.preuves, codes.publique, codes.enveloppes)

    @routes.post("/codes/gardes", status_code=204)
    def garder_codes(requete: Request, code: CodePresente) -> None:
        comptes.garder_codes(requete.cookies.get(COOKIE_SESSION), code.preuve)

    # Clé des positions

    @routes.get("/cle")
    def cle(session: Connectee) -> dict[str, str | None]:
        return comptes.cle(session)

    @routes.put("/cle", status_code=204)
    def proteger_positions(requete: Request, cle: CleDeLaPasskey) -> None:
        comptes.proteger(requete.cookies.get(COOKIE_SESSION), cle.passkey, cle.protection())

    @routes.post("/cle/code")
    def ouvrir_avec_code(session: Connectee, code: CodePresente) -> dict[str, str | None]:
        return comptes.ouvrir_avec_code(session, code.preuve)

    # Connexion à My Renault (EF-41). Chaque réponse décrit où elle en est.

    @routes.get("/renault")
    async def renault(session: Connectee) -> dict[str, Any]:
        return await run_in_threadpool(connexions.etat, session)

    @routes.post("/renault/connexion")
    async def connecter_renault(requete: Request, session: Connectee, saisie: Identifiants) -> dict[str, Any]:
        if not session.confirmee:
            raise Refus("Confirmez d'abord avec votre passkey.")
        await connexions.commencer(session.utilisateur, requete.state.jeton, saisie.identifiant, saisie.mot_de_passe.get_secret_value())
        return await run_in_threadpool(connexions.etat, session)

    @routes.post("/renault/adresse")
    async def choisir_adresse(session: Connectee, choix: AdresseChoisie) -> dict[str, Any]:
        await connexions.envoyer_code(session.utilisateur, choix.numero)
        return await run_in_threadpool(connexions.etat, session)

    @routes.post("/renault/code")
    async def verifier_code(requete: Request, session: Connectee, saisie: CodeRecu) -> dict[str, Any]:
        await connexions.verifier_code(session.utilisateur, requete.state.jeton, saisie.code)
        return await run_in_threadpool(connexions.etat, session)

    @routes.delete("/renault/connexion")
    async def abandonner(session: Connectee) -> dict[str, Any]:
        await connexions.abandonner(session.utilisateur)
        return await run_in_threadpool(connexions.etat, session)

    @routes.post("/renault/deconnexion")
    async def deconnecter_renault(requete: Request, session: Connectee, choix: Depart) -> dict[str, Any]:
        await connexions.deconnecter(session.utilisateur, requete.state.jeton, attendu=choix.compte, fermer_sessions=choix.fermer_sessions)
        return await run_in_threadpool(connexions.etat, session)

    @routes.post("/compte/suppression", status_code=204)
    async def supprimer_compte(requete: Request, reponse: Response, choix: Depart) -> None:
        utilisateur = await run_in_threadpool(
            comptes.supprimer_compte, requete.state.jeton, attendu=choix.compte, fermer_sessions=choix.fermer_sessions
        )
        await connexions.abandonner(utilisateur)  # un mot de passe My Renault peut être en mémoire
        oublier(reponse)

    @routes.put("/renault/suivis", status_code=204)
    def choisir_voitures(requete: Request, choix: VoituresChoisies) -> None:
        connexions.choisir_voitures(requete.state.jeton, choix.vehicules, attendu=choix.compte)

    api.include_router(routes)
