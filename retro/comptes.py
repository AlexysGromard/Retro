"""Comptes Rétro : passkeys et sessions, sans mot de passe ni adresse e-mail (EF-40, ENF-08).

La base ne garde que la clé publique de chaque passkey et l'empreinte des sessions :
une copie de la base ne permet pas de se connecter.

    uv run python -m retro.comptes   # supprime le compte, si la passkey est perdue
"""

import hashlib
import logging
import secrets
import sqlite3
import sys
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import webauthn
from webauthn.helpers import options_to_json_dict
from webauthn.helpers.cose import COSEAlgorithmIdentifier
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from retro.base import creer
from retro.reglages import Reglages

journal = logging.getLogger("retro.comptes")

SCHEMA = """
CREATE TABLE IF NOT EXISTS utilisateurs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,      -- jamais réutilisé après une suppression
    identifiant TEXT NOT NULL UNIQUE,          -- nom affiché par l'appareil à côté de la passkey
    identifiant_passkey BLOB NOT NULL UNIQUE,  -- « user handle » WebAuthn, tiré au hasard
    cree_le TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS passkeys (
    id INTEGER PRIMARY KEY,
    utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs (id) ON DELETE CASCADE,
    identifiant_cle BLOB NOT NULL UNIQUE,
    cle_publique BLOB NOT NULL,
    compteur INTEGER NOT NULL,
    creee_le TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    empreinte BLOB PRIMARY KEY,
    utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs (id) ON DELETE CASCADE,
    ouverte_le INTEGER NOT NULL,               -- en secondes, comme utilisee_le et expire_le
    utilisee_le INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS defis (             -- inscriptions et connexions en cours
    empreinte BLOB PRIMARY KEY,
    usage TEXT NOT NULL,
    defi BLOB NOT NULL,
    identifiant TEXT,
    identifiant_passkey BLOB,
    expire_le INTEGER NOT NULL
);
"""

DUREE_DEFI = 5 * 60
DUREE_SESSION = 30 * 24 * 3600
DUREE_INACTIVITE = 7 * 24 * 3600
# L'utilisation d'une session est notée une fois par heure, pas à chaque appel du site
PRECISION_UTILISATION = 3600

# ES256 est accepté par tous les appareils, RS256 par les anciens Windows
ALGORITHMES = [COSEAlgorithmIdentifier.ECDSA_SHA_256, COSEAlgorithmIdentifier.RSASSA_PKCS1_v1_5_SHA_256]
# Sans lettres ni chiffres qui se confondent à la lecture
ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"

Usage = Literal["inscription", "connexion"]


class Refus(Exception):
    """Demande refusée, avec un message à montrer à l'utilisateur."""


def empreinte(jeton: str) -> bytes:
    # Le jeton est long et tiré au hasard : une empreinte simple suffit, il ne peut pas être deviné
    return hashlib.sha256(jeton.encode()).digest()


class Comptes:
    def __init__(self, chemin: Path, origine: str) -> None:
        self.chemin, self.origine = chemin, origine
        self.domaine = urlsplit(origine).hostname or ""
        creer(chemin, SCHEMA)

    @contextmanager
    def ouvrir(self) -> Iterator[sqlite3.Connection]:
        """Connexion où chaque requête est enregistrée aussitôt, sauf entre BEGIN et COMMIT."""
        with closing(sqlite3.connect(self.chemin, isolation_level=None)) as cnx:
            cnx.execute("PRAGMA foreign_keys = ON")
            yield cnx

    # Inscription

    def inscription_ouverte(self) -> bool:
        """Un seul compte tant que les véhicules n'ont pas de propriétaire : un second verrait ceux du premier (#19)."""
        with self.ouvrir() as cnx:
            return not cnx.execute("SELECT 1 FROM utilisateurs").fetchone()

    def commencer_inscription(self) -> tuple[str, dict[str, Any]]:
        if not self.inscription_ouverte():
            raise Refus("Un compte existe déjà : connectez-vous.")
        identifiant = "retro-" + "".join(secrets.choice(ALPHABET) for _ in range(6))
        identifiant_passkey = secrets.token_bytes(64)
        options = webauthn.generate_registration_options(
            rp_id=self.domaine,
            rp_name="Rétro",
            user_name=identifiant,
            user_display_name=identifiant,
            user_id=identifiant_passkey,
            timeout=DUREE_DEFI * 1000,
            authenticator_selection=AuthenticatorSelectionCriteria(
                # La passkey porte le compte : on se connecte sans rien saisir
                resident_key=ResidentKeyRequirement.REQUIRED,
                require_resident_key=True,
                user_verification=UserVerificationRequirement.REQUIRED,
            ),
            supported_pub_key_algs=ALGORITHMES,
        )
        # Certains gestionnaires de mots de passe n'activent PRF qu'à la création : sans cette demande,
        # la passkey ne pourrait pas ouvrir la clé des positions (#37)
        json = options_to_json_dict(options) | {"extensions": {"prf": {}}}
        return self._garder_defi("inscription", options.challenge, identifiant, identifiant_passkey), json

    def terminer_inscription(self, jeton: str | None, reponse: dict[str, Any]) -> str:
        """Crée le compte et sa passkey, puis ouvre une session."""
        defi, identifiant, identifiant_passkey = self._consommer_defi("inscription", jeton)
        cle = webauthn.verify_registration_response(
            credential=reponse,
            expected_challenge=defi,
            expected_rp_id=self.domaine,
            expected_origin=self.origine,
            require_user_verification=True,
            supported_pub_key_algs=ALGORITHMES,
        )
        date = datetime.now(UTC).isoformat(timespec="seconds")
        with self.ouvrir() as cnx, cnx:
            cnx.execute("BEGIN IMMEDIATE")  # deux inscriptions simultanées ne créent qu'un compte
            if cnx.execute("SELECT 1 FROM utilisateurs").fetchone():
                raise Refus("Un compte existe déjà : connectez-vous.")
            utilisateur = cnx.execute(
                "INSERT INTO utilisateurs (identifiant, identifiant_passkey, cree_le) VALUES (?, ?, ?)",
                (identifiant, identifiant_passkey, date),
            ).lastrowid
            cnx.execute(
                "INSERT INTO passkeys (utilisateur_id, identifiant_cle, cle_publique, compteur, creee_le) "
                "VALUES (?, ?, ?, ?, ?)",
                (utilisateur, cle.credential_id, cle.credential_public_key, cle.sign_count, date),
            )
            return self._ouvrir_session(cnx, utilisateur)

    # Connexion

    def commencer_connexion(self) -> tuple[str, dict[str, Any]]:
        options = webauthn.generate_authentication_options(
            rp_id=self.domaine, timeout=DUREE_DEFI * 1000, user_verification=UserVerificationRequirement.REQUIRED
        )
        return self._garder_defi("connexion", options.challenge), options_to_json_dict(options)

    def terminer_connexion(self, jeton: str | None, reponse: dict[str, Any]) -> str:
        defi, *_ = self._consommer_defi("connexion", jeton)
        cle = webauthn.helpers.parse_authentication_credential_json(reponse)
        with self.ouvrir() as cnx, cnx:
            cnx.execute("BEGIN IMMEDIATE")  # deux connexions simultanées ne lisent pas le même compteur
            ligne = cnx.execute(
                "SELECT passkeys.id, utilisateur_id, identifiant_passkey, cle_publique, compteur FROM passkeys "
                "JOIN utilisateurs ON utilisateurs.id = utilisateur_id WHERE identifiant_cle = ?",
                (cle.raw_id,),
            ).fetchone()
            if not ligne:
                raise Refus("Cette passkey ne correspond à aucun compte Rétro.")
            passkey, utilisateur, identifiant_passkey, cle_publique, compteur = ligne
            # La bibliothèque ne vérifie pas que la passkey désigne bien ce compte
            if cle.response.user_handle != identifiant_passkey:
                raise ValueError("compte différent de celui de la passkey")
            verifiee = webauthn.verify_authentication_response(
                credential=cle,
                expected_challenge=defi,
                expected_rp_id=self.domaine,
                expected_origin=self.origine,
                credential_public_key=cle_publique,
                credential_current_sign_count=compteur,
                require_user_verification=True,
            )
            cnx.execute("UPDATE passkeys SET compteur = ? WHERE id = ?", (verifiee.new_sign_count, passkey))
            return self._ouvrir_session(cnx, utilisateur)

    # Sessions

    def _ouvrir_session(self, cnx: sqlite3.Connection, utilisateur: int) -> str:
        jeton, maintenant = secrets.token_urlsafe(32), int(time.time())
        cnx.execute("DELETE FROM sessions WHERE ouverte_le <= ?", (maintenant - DUREE_SESSION,))
        cnx.execute("INSERT INTO sessions VALUES (?, ?, ?, ?)", (empreinte(jeton), utilisateur, maintenant, maintenant))
        return jeton

    def utilisateur(self, jeton: str | None) -> int | None:
        """Compte de cette session, ou None si elle est inconnue, fermée ou trop ancienne."""
        if not jeton:
            return None
        maintenant = int(time.time())
        with self.ouvrir() as cnx:
            ligne = cnx.execute(
                "SELECT utilisateur_id, utilisee_le FROM sessions WHERE empreinte = ? AND ouverte_le > ? AND utilisee_le > ?",
                (empreinte(jeton), maintenant - DUREE_SESSION, maintenant - DUREE_INACTIVITE),
            ).fetchone()
            if not ligne:
                return None
            if maintenant - ligne[1] >= PRECISION_UTILISATION:
                try:
                    cnx.execute("UPDATE sessions SET utilisee_le = ? WHERE empreinte = ?", (maintenant, empreinte(jeton)))
                except sqlite3.DatabaseError as exc:
                    # Disque plein, par exemple : l'historique reste consultable (ENF-11)
                    journal.warning("Utilisation de la session non notée : %s", exc)
            return ligne[0]

    def fermer_session(self, jeton: str | None) -> None:
        if jeton:
            with self.ouvrir() as cnx:
                cnx.execute("DELETE FROM sessions WHERE empreinte = ?", (empreinte(jeton),))

    # Défis

    def _garder_defi(
        self, usage: Usage, defi: bytes, identifiant: str | None = None, identifiant_passkey: bytes | None = None
    ) -> str:
        """Garde le défi côté serveur ; le navigateur ne reçoit qu'un jeton, dans un cookie."""
        jeton, maintenant = secrets.token_urlsafe(32), int(time.time())
        with self.ouvrir() as cnx:
            cnx.execute("DELETE FROM defis WHERE expire_le <= ?", (maintenant,))
            cnx.execute(
                "INSERT INTO defis VALUES (?, ?, ?, ?, ?, ?)",
                (empreinte(jeton), usage, defi, identifiant, identifiant_passkey, maintenant + DUREE_DEFI),
            )
        return jeton

    def _consommer_defi(self, usage: Usage, jeton: str | None) -> tuple[bytes, str, bytes]:
        """Supprime le défi avant toute vérification : il ne sert qu'une fois, même si elle échoue."""
        with self.ouvrir() as cnx:
            ligne = cnx.execute(
                "DELETE FROM defis WHERE empreinte = ? AND usage = ? "
                "RETURNING expire_le, defi, identifiant, identifiant_passkey",
                (empreinte(jeton or ""), usage),
            ).fetchone()
        if not ligne or ligne[0] <= time.time():
            raise Refus("La demande a expiré. Réessayez.")
        return ligne[1:]

    # Suppression

    def tout_supprimer(self) -> None:
        """Supprime le compte, ses passkeys, ses sessions et les connexions en cours. Les relevés sont gardés."""
        with self.ouvrir() as cnx, cnx:
            cnx.execute("BEGIN IMMEDIATE")
            for table in ("defis", "sessions", "passkeys", "utilisateurs"):
                cnx.execute(f"DELETE FROM {table}")


def main() -> int:
    reglages = Reglages.depuis_environnement()
    if not reglages.base.exists():
        print(f"Aucune base dans {reglages.base} : il n'y a pas de compte à supprimer.")
        return 1
    print("Le compte Rétro, sa passkey et ses sessions vont être supprimés. Les relevés de la voiture sont gardés.")
    if input("Tapez « oui » pour confirmer : ").strip().lower() != "oui":
        print("Rien n'a été supprimé.")
        return 1
    Comptes(reglages.base, reglages.origine).tout_supprimer()
    print("Compte supprimé. Ouvrez Rétro pour en créer un autre tout de suite : il appartient au premier qui s'inscrit.")
    print("Supprimez aussi l'ancienne passkey « Rétro » de votre appareil, qui continuerait à la proposer.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
