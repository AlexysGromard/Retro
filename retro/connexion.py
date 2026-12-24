"""Connexion d'un compte Rétro à My Renault, depuis le site (EF-41).

Le mot de passe est transmis à Renault. Il n'est ni enregistré ni journalisé, et reste en mémoire 10 minutes au plus si
Renault demande un code envoyé par e-mail. Seul le jeton de session est gardé, chiffré par retro/coffre.py : le site ne
peut pas le relire. Le collecteur s'en sert ensuite pour chercher les voitures.

Tout est en mémoire : un seul programme sert l'API, et un redémarrage annule les connexions en cours.
"""

import asyncio
import hashlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import aiohttp
from renault_api.exceptions import RenaultException
from renault_api.gigya.exceptions import (
    InvalidCredentialsException,
    InvalidVerificationCodeException,
    PendingTwoFactorAuthenticationException,
)
from renault_api.gigya.models import GigyaTfaEmail
from renault_api.renault_session import RenaultSession
from starlette.concurrency import run_in_threadpool

from retro.base import oui_non
from retro.coffre import chiffrer, nommer
from retro.comptes import Comptes, Session, date, demander_fermeture
from retro.defis import Essais, Refus
from retro.renault import A_VALIDER, BLOQUE, CAPTCHA, code_gigya, resumer

journal = logging.getLogger("retro.connexion")

PAYS = "fr_FR"
DUREE_TENTATIVE = 10 * 60
DELAI_RENAULT = 50  # pour une étape entière ; le site attend un peu plus longtemps
# Renault bloque un compte, ou l'adresse de l'ordinateur qui héberge Rétro, après un nombre d'essais qu'il ne dit pas.
# Chaque connexion compte, réussie ou non.
CONNEXIONS_PAR_COMPTE = 5
CONNEXIONS_EN_TOUT = 20
DUREE_BLOCAGE = 30 * 60
ENVOIS_MAXIMUM = 3
CODES_FAUX_MAXIMUM = 5

TROP_DE_CONNEXIONS = "Trop de connexions à My Renault en une heure. Réessayez plus tard, pour que Renault ne bloque pas votre compte."
BLOCAGE = "Renault bloque les connexions pour le moment, après trop d'essais. Réessayez dans une demi-heure."
RECOMMENCER = "La connexion n'a pas abouti. Recommencez depuis le début."


@dataclass
class Tentative:
    """Connexion en attente du code envoyé par e-mail. `renault` garde le mot de passe jusque-là."""

    web: aiohttp.ClientSession = field(repr=False)  # une par tentative : aucun cookie partagé entre deux personnes
    renault: RenaultSession = field(repr=False)
    personne: str  # empreinte de l'identifiant My Renault
    adresses: list[GigyaTfaEmail] = field(default_factory=list)
    choisie: int | None = None  # adresse à qui le code a été envoyé
    envois: int = 0
    codes_faux: int = 0
    minuteur: asyncio.Task[None] | None = None


class Connexions:
    def __init__(self, comptes: Comptes) -> None:
        self.comptes = comptes
        self.tentatives: dict[int, Tentative] = {}  # par compte Rétro
        self.occupes: set[int] = set()
        self.abandons: set[int] = set()  # demandés pendant que Renault répond
        self.essais = Essais(CONNEXIONS_PAR_COMPTE, 3600, TROP_DE_CONNEXIONS)
        self.essais_en_tout = Essais(CONNEXIONS_EN_TOUT, 3600, TROP_DE_CONNEXIONS)
        self.blocages = Essais(1, DUREE_BLOCAGE, BLOCAGE)

    # Ce que le site affiche

    def statut(self, utilisateur: int) -> str | None:
        """None si ce compte n'a jamais été connecté à My Renault."""
        with self.comptes.ouvrir() as cnx:
            ligne = cnx.execute("SELECT statut FROM connexions_renault WHERE utilisateur_id = ?", (utilisateur,)).fetchone()
        return ligne[0] if ligne else None

    def etat(self, session: Session) -> dict[str, Any]:
        with self.comptes.ouvrir() as cnx:
            pret = cnx.execute("SELECT 1 FROM cle_publique").fetchone()
            connexion = cnx.execute(
                "SELECT statut, listee_le FROM connexions_renault WHERE utilisateur_id = ?", (session.utilisateur,)
            ).fetchone()
            (compte,) = cnx.execute("SELECT identifiant FROM utilisateurs WHERE id = ?", (session.utilisateur,)).fetchone()
            voitures = cnx.execute(
                "SELECT id, modele, suivi, transmet FROM vehicules WHERE utilisateur_id = ? AND presente ORDER BY id", (session.utilisateur,)
            ).fetchall()
        tentative = self.tentatives.get(session.utilisateur)
        return {
            "compte": compte,
            "confirme": session.confirmee,
            "pret": pret is not None,  # le collecteur a déjà tourné : l'accès pourra être chiffré
            "statut": connexion and connexion[0],
            "listee": bool(connexion and connexion[1]),
            "adresses": [a.obfuscated or "Adresse masquée" for a in tentative.adresses] if tentative else None,
            "adresse": tentative and tentative.choisie,
            "vehicules": [
                {"id": numero, "modele": modele, "suivi": oui_non(suivi), "transmet": oui_non(transmet)}
                for numero, modele, suivi, transmet in voitures
            ],
        }

    # Étapes

    async def commencer(self, utilisateur: int, jeton: str, identifiant: str, mot_de_passe: str) -> None:
        async with self._seul(utilisateur):
            if not (await run_in_threadpool(self._cle_publique)):
                raise Refus("La collecte n'a pas encore démarré. Vérifiez que Rétro est bien lancé, puis réessayez.", 503)
            personne = hashlib.sha256(identifiant.casefold().encode()).hexdigest()
            self._compter(utilisateur, personne)
            await self._oublier(utilisateur)
            web = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30))
            tentative = Tentative(web, RenaultSession(web, locale=PAYS), personne)
            try:
                async with self._appeler(personne):
                    try:
                        await tentative.renault.login(identifiant, mot_de_passe)
                    except PendingTwoFactorAuthenticationException:
                        tentative.adresses = await tentative.renault.get_two_factor_auth_emails()
                        if not tentative.adresses:
                            raise Refus(
                                "Renault demande un code, mais n'a aucune adresse e-mail où l'envoyer. "
                                "Ajoutez-en une dans votre compte My Renault, puis réessayez."
                            ) from None
                        if len(tentative.adresses) == 1:
                            await self._envoyer(tentative, 0)
                if not tentative.adresses:
                    await self._enregistrer(utilisateur, jeton, tentative)
                elif await run_in_threadpool(self.comptes.session, jeton) is None:
                    raise Refus("Connectez-vous", 401)
                else:
                    self._verifier_abandon(utilisateur)
            except BaseException:
                await web.close()
                raise
            if not tentative.adresses:
                await web.close()
                return
            self.tentatives[utilisateur] = tentative
            tentative.minuteur = asyncio.create_task(self._expirer(utilisateur))

    async def envoyer_code(self, utilisateur: int, numero: int) -> None:
        """Première demande, quand il y a plusieurs adresses, ou nouvel envoi."""
        async with self._seul(utilisateur):
            tentative = self._en_cours(utilisateur)
            if numero >= len(tentative.adresses):
                raise Refus("Cette adresse n'existe pas.", 404)
            if tentative.envois >= ENVOIS_MAXIMUM:
                raise Refus("Renault a déjà envoyé plusieurs codes. Regardez dans vos courriers indésirables, ou recommencez plus tard.", 429)
            async with self._fermer_si_echec(utilisateur), self._appeler(tentative.personne):
                await self._envoyer(tentative, numero)

    async def verifier_code(self, utilisateur: int, jeton: str, code: str) -> None:
        async with self._seul(utilisateur):
            tentative = self._en_cours(utilisateur)
            if tentative.choisie is None:
                raise Refus("Choisissez d'abord où recevoir le code.", 409)
            # Le code ne sert qu'une fois, et la bibliothèque oublie le mot de passe dès qu'il est accepté :
            # après tout autre échec qu'un code faux, il faut repartir du début
            async with self._fermer_si_echec(utilisateur):
                async with self._appeler(tentative.personne):
                    try:
                        await tentative.renault.complete_two_factor_auth(code)
                    except InvalidVerificationCodeException:
                        tentative.codes_faux += 1
                        if tentative.codes_faux >= CODES_FAUX_MAXIMUM:
                            raise Refus(f"Trop de codes incorrects. {RECOMMENCER}") from None
                        raise CodeFaux("Code incorrect. Vérifiez le dernier e-mail reçu, puis réessayez.", 422) from None
                    except PendingTwoFactorAuthenticationException:  # Renault demande encore un code
                        raise Refus(RECOMMENCER, 502) from None
                await self._enregistrer(utilisateur, jeton, tentative)
            await self._oublier(utilisateur)

    async def abandonner(self, utilisateur: int) -> None:
        """Demandé par l'utilisateur, à tout moment."""
        if utilisateur in self.occupes:
            self.abandons.add(utilisateur)
        await self._oublier(utilisateur)

    async def _oublier(self, utilisateur: int) -> None:
        """Oublie la connexion en cours, et le mot de passe avec elle."""
        if tentative := self.tentatives.pop(utilisateur, None):
            if tentative.minuteur and tentative.minuteur is not asyncio.current_task():
                tentative.minuteur.cancel()
            await tentative.web.close()

    async def fermer(self) -> None:
        for utilisateur in list(self.tentatives):
            await self._oublier(utilisateur)

    async def deconnecter(self, utilisateur: int, jeton: str, *, attendu: str, fermer_sessions: bool) -> None:
        """Arrête la collecte et efface l'accès (EF-44). L'historique reste."""
        async with self._seul(utilisateur):
            await run_in_threadpool(self._effacer, jeton, attendu, fermer_sessions)
            await self._oublier(utilisateur)

    def _effacer(self, jeton: str, attendu: str, fermer_sessions: bool) -> None:
        with self.comptes.modifier_compte(jeton, attendu=attendu) as (cnx, session):
            if fermer_sessions:
                demander_fermeture(cnx, session.utilisateur)
            cnx.execute("DELETE FROM connexions_renault WHERE utilisateur_id = ?", (session.utilisateur,))
            # Sans historique, il ne resterait que le numéro de série d'une voiture que plus rien ne relève
            cnx.execute(
                "DELETE FROM vehicules WHERE utilisateur_id = ? AND id NOT IN (SELECT vehicule_id FROM releves)", (session.utilisateur,)
            )
        self.comptes.vider_journal()
        journal.info("Compte %d déconnecté de My Renault", session.utilisateur)

    def choisir_voitures(self, jeton: str, voitures: list[int], *, attendu: str) -> None:
        with self.comptes.modifier_compte(jeton, attendu=attendu) as (cnx, session):
            cnx.execute("UPDATE vehicules SET suivi = 0 WHERE utilisateur_id = ? AND presente", (session.utilisateur,))
            cnx.executemany(
                "UPDATE vehicules SET suivi = 1 WHERE id = ? AND utilisateur_id = ?", [(v, session.utilisateur) for v in voitures]
            )

    # Détails

    def _cle_publique(self) -> bytes | None:
        with self.comptes.ouvrir() as cnx:
            ligne = cnx.execute("SELECT valeur FROM cle_publique").fetchone()
        return ligne and ligne[0]

    def _compter(self, utilisateur: int, personne: str) -> None:
        """Sans attente entre la vérification et le compte : deux demandes simultanées ne passent pas ensemble."""
        if self.blocages.nombre_de_cles() > 1:  # deux comptes My Renault bloqués : c'est sans doute l'adresse de Rétro
            raise Refus(BLOCAGE, 429)
        self.blocages.verifier(personne)
        essais = [(self.essais, f"compte {utilisateur}"), (self.essais, personne), (self.essais_en_tout, "")]
        for compteur, cle in essais:
            compteur.verifier(cle)
        for compteur, cle in essais:
            compteur.noter(cle)

    def _en_cours(self, utilisateur: int) -> Tentative:
        if tentative := self.tentatives.get(utilisateur):
            return tentative
        raise Refus("La connexion a expiré. Recommencez depuis le début.", 409)

    async def _expirer(self, utilisateur: int) -> None:
        await asyncio.sleep(DUREE_TENTATIVE)
        await self._oublier(utilisateur)

    async def _envoyer(self, tentative: Tentative, numero: int) -> None:
        tentative.envois += 1
        await tentative.renault.request_two_factor_auth_code(tentative.adresses[numero].id)
        tentative.choisie = numero

    def _verifier_abandon(self, utilisateur: int) -> None:
        if utilisateur in self.abandons:
            raise Refus("Connexion annulée.", 409)

    async def _enregistrer(self, utilisateur: int, jeton: str, tentative: Tentative) -> None:
        self._verifier_abandon(utilisateur)
        if not tentative.renault.login_token:
            raise Refus(RECOMMENCER, 502)
        # « personne » permet au collecteur de reconnaître deux accès au même compte My Renault
        acces = {"locale": PAYS, "login_token": tentative.renault.login_token, "personne": tentative.personne}
        await run_in_threadpool(self._ecrire, jeton, acces)

    def _ecrire(self, jeton: str, acces: dict[str, str]) -> None:
        """Revérifie la session Rétro : elle a pu être fermée pendant que Renault répondait."""
        with self.comptes.modifier_compte(jeton, confirmee=False) as (cnx, session):
            # Lue ici, et non avant : elle ne peut plus être remplacée d'ici la fin de l'enregistrement
            publique = cnx.execute("SELECT valeur FROM cle_publique").fetchone()[0]
            compte = cnx.execute("SELECT identifiant FROM utilisateurs WHERE id = ?", (session.utilisateur,)).fetchone()[0]
            cnx.execute("DELETE FROM connexions_renault WHERE utilisateur_id = ?", (session.utilisateur,))
            cnx.execute(
                "INSERT INTO connexions_renault (utilisateur_id, cle, acces, connectee_le) VALUES (?, ?, ?, ?)",
                (session.utilisateur, nommer(publique), chiffrer(publique, compte, acces), date()),
            )
        journal.info("Compte %d connecté à My Renault", session.utilisateur)

    @asynccontextmanager
    async def _seul(self, utilisateur: int) -> AsyncIterator[None]:
        """Une demande à la fois par compte : un double clic enverrait deux codes, et le premier ne marcherait plus."""
        if utilisateur in self.occupes:
            raise Refus("Une demande est déjà en cours. Patientez quelques secondes.", 409)
        self.occupes.add(utilisateur)
        try:
            yield
        finally:
            self.occupes.discard(utilisateur)
            self.abandons.discard(utilisateur)

    @asynccontextmanager
    async def _fermer_si_echec(self, utilisateur: int) -> AsyncIterator[None]:
        try:
            yield
        except CodeFaux:
            raise
        except BaseException:
            await self._oublier(utilisateur)
            raise

    @asynccontextmanager
    async def _appeler(self, personne: str) -> AsyncIterator[None]:
        """Entoure tous les appels à Renault. Le texte d'une erreur peut contenir un code ou un jeton : il n'en sort pas."""
        try:
            async with asyncio.timeout(DELAI_RENAULT):
                yield
        except Refus:
            raise
        except InvalidCredentialsException:
            raise Refus("Renault ne reconnaît pas cet identifiant ou ce mot de passe.") from None
        except Exception as exc:
            code = code_gigya(exc)
            journal.warning("Connexion à My Renault impossible (%s)", resumer(exc))
            if code == BLOQUE:
                self.blocages.noter(personne)
                raise Refus(BLOCAGE, 429) from None
            if code in A_VALIDER | CAPTCHA:
                raise Refus(
                    "Renault attend quelque chose de vous. Connectez-vous sur le site ou l'application My Renault, "
                    "faites ce qui est demandé, puis réessayez ici."
                ) from None
            if isinstance(exc, (RenaultException, aiohttp.ClientError, TimeoutError)) and code is None:
                raise Refus("Renault ne répond pas. Réessayez dans quelques minutes.", 502) from None
            raise Refus(RECOMMENCER, 502) from None


class CodeFaux(Refus):
    """Le seul échec après lequel la connexion en cours continue."""
