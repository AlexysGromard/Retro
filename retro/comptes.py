"""Comptes Rétro : passkeys, codes de récupération et sessions, sans mot de passe ni adresse e-mail (EF-40, ENF-08).

La base ne garde que la clé publique de chaque passkey et l'empreinte des codes et des sessions :
une copie de la base ne permet pas de se connecter.

    uv run python -m retro.comptes   # supprime le compte, si les passkeys et les codes sont perdus
"""

import hashlib
import logging
import secrets
import sqlite3
import sys
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import webauthn
from webauthn.helpers import options_to_json_dict
from webauthn.helpers.cose import COSEAlgorithmIdentifier
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)
from webauthn.registration.verify_registration_response import VerifiedRegistration

from retro.base import creer
from retro.defis import DUREE_DEFI, Defi, Defis, Essais, Refus, Usage
from retro.reglages import Reglages

journal = logging.getLogger("retro.comptes")

SCHEMA = """
CREATE TABLE IF NOT EXISTS utilisateurs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,      -- jamais réutilisé après une suppression
    identifiant TEXT NOT NULL UNIQUE,          -- nom affiché par l'appareil à côté de la passkey
    identifiant_passkey BLOB NOT NULL UNIQUE,  -- « user handle » WebAuthn, tiré au hasard
    cree_le TEXT NOT NULL,
    codes_gardes INTEGER NOT NULL DEFAULT 0    -- l'utilisateur a dit avoir mis ses codes en lieu sûr
);
CREATE TABLE IF NOT EXISTS passkeys (
    id INTEGER PRIMARY KEY,
    utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs (id) ON DELETE CASCADE,
    identifiant_cle BLOB NOT NULL UNIQUE,
    cle_publique BLOB NOT NULL,
    compteur INTEGER NOT NULL,
    creee_le TEXT NOT NULL,
    nom TEXT NOT NULL DEFAULT 'Passkey',
    utilisee_le TEXT                           -- dernière connexion
);
CREATE TABLE IF NOT EXISTS codes_recuperation (
    empreinte BLOB PRIMARY KEY,
    utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs (id) ON DELETE CASCADE,
    utilise_le TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
    empreinte BLOB PRIMARY KEY,
    utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs (id) ON DELETE CASCADE,
    ouverte_le INTEGER NOT NULL,               -- en secondes, comme utilisee_le
    utilisee_le INTEGER NOT NULL,
    passkey_id INTEGER REFERENCES passkeys (id) ON DELETE CASCADE
);
"""
# Reprend une base créée avant les codes de récupération. Il faut se reconnecter une fois :
# on ne sait pas quelle passkey a ouvert les anciennes sessions.
MISE_A_JOUR = """
ALTER TABLE utilisateurs ADD COLUMN codes_gardes INTEGER NOT NULL DEFAULT 0;
ALTER TABLE passkeys ADD COLUMN nom TEXT NOT NULL DEFAULT 'Passkey';
ALTER TABLE passkeys ADD COLUMN utilisee_le TEXT;
ALTER TABLE sessions ADD COLUMN passkey_id INTEGER REFERENCES passkeys (id) ON DELETE CASCADE;
DELETE FROM sessions;
DROP TABLE IF EXISTS defis;
"""

DUREE_SESSION = 30 * 24 * 3600
DUREE_INACTIVITE = 7 * 24 * 3600
# Modifier son compte demande une connexion récente : un cookie volé ou un ordinateur laissé ouvert ne suffit pas
DUREE_CONFIRMATION = 5 * 60
# L'utilisation d'une session est notée une fois par heure, pas à chaque appel du site
PRECISION_UTILISATION = 3600
NOMBRE_DE_CODES = 10
# La réponse a pu se perdre après la création de la passkey
CODE_REFUSE = "Ce code est inconnu, ou il a déjà servi. Si vous venez de créer une passkey, connectez-vous avec elle."

# ES256 est accepté par tous les appareils, RS256 par les anciens Windows
ALGORITHMES = [COSEAlgorithmIdentifier.ECDSA_SHA_256, COSEAlgorithmIdentifier.RSASSA_PKCS1_v1_5_SHA_256]
# Sans lettres ni chiffres qui se confondent à la lecture
ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"
# Nom proposé pour une nouvelle passkey, d'après l'« AAGUID » donné par le gestionnaire qui la garde
# (liste : github.com/passkeydeveloper/passkey-authenticator-aaguids)
GESTIONNAIRES = {
    "fbfc3007-154e-4ecc-8c0b-6e020557d7bd": "Apple",
    "dd4ec289-e01d-41c9-bb89-70fa845d4bf2": "Apple",
    "ea9b8d66-4d01-1d21-3ce4-b6b48cb575d4": "Google",
    "adce0002-35bc-c60a-648b-0b25f1f05503": "Chrome sur Mac",
    "08987058-cadc-4b81-b6e1-30de50dcbe96": "Windows Hello",
    "9ddd1817-af5a-4672-a2b9-3e3dd95000a9": "Windows Hello",
    "6028b017-b1d4-4c02-b4b3-afcdafc96bb2": "Windows Hello",
    "d3452668-01fd-4c12-926c-83a4204853aa": "Microsoft",
    "53414d53-554e-4700-0000-000000000000": "Samsung Pass",
    "bada5566-a7aa-401f-bd96-45619a55120d": "1Password",
    "d548826e-79b4-db40-a3d8-11116f7e8349": "Bitwarden",
    "531126d6-e717-415c-9320-3d9aa6981239": "Dashlane",
    "50726f74-6f6e-5061-7373-50726f746f6e": "Proton Pass",
}


@dataclass(frozen=True)
class Session:
    utilisateur: int
    passkey: int  # celle qui l'a ouverte
    confirmee: bool  # ouverte il y a peu : le compte peut être modifié


def empreinte(secret: bytes) -> bytes:
    # Les jetons et les codes sont longs et tirés au hasard : une empreinte simple suffit, ils ne se devinent pas
    return hashlib.sha256(secret).digest()


def date() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Comptes:
    def __init__(self, chemin: Path, origine: str) -> None:
        self.chemin, self.origine = chemin, origine
        self.domaine = urlsplit(origine).hostname or ""
        self.defis, self.essais = Defis(), Essais()
        creer(chemin, SCHEMA)
        with self.modifier() as cnx:
            if "nom" not in {colonne[1] for colonne in cnx.execute("PRAGMA table_info(passkeys)")}:
                for requete in MISE_A_JOUR.split(";"):
                    cnx.execute(requete)

    @contextmanager
    def ouvrir(self) -> Iterator[sqlite3.Connection]:
        """Connexion où chaque requête est enregistrée aussitôt."""
        with closing(sqlite3.connect(self.chemin, isolation_level=None)) as cnx:
            cnx.execute("PRAGMA foreign_keys = ON")
            yield cnx

    @contextmanager
    def modifier(self) -> Iterator[sqlite3.Connection]:
        """Plusieurs requêtes enregistrées ensemble ou pas du tout, sans qu'une autre demande s'y glisse."""
        with self.ouvrir() as cnx, cnx:
            cnx.execute("BEGIN IMMEDIATE")
            yield cnx

    @contextmanager
    def modifier_compte(self, jeton: str | None, *, confirmee: bool = True) -> Iterator[tuple[sqlite3.Connection, Session]]:
        """Revérifie la session au moment d'écrire : une récupération du compte vient peut-être de la fermer."""
        with self.modifier() as cnx:
            session = self._lire_session(cnx, jeton)
            if not session:
                raise Refus("Connectez-vous", 401)
            if confirmee and not session.confirmee:
                raise Refus("Confirmez d'abord avec votre passkey.")
            yield cnx, session

    # Création d'une passkey : à l'inscription, depuis son compte ou avec un code

    def _demander_passkey(self, usage: Usage, **contexte: Any) -> tuple[str, dict[str, Any]]:
        """Options à donner à l'appareil, et jeton de la demande."""
        utilisateur, existantes = contexte.get("utilisateur"), []
        if utilisateur is None:
            identifiant, identifiant_passkey = contexte["identifiant"], contexte["identifiant_passkey"]
        else:
            with self.ouvrir() as cnx:
                identifiant, identifiant_passkey = cnx.execute(
                    "SELECT identifiant, identifiant_passkey FROM utilisateurs WHERE id = ?", (utilisateur,)
                ).fetchone()
            existantes = self._passkeys(utilisateur)
        options = webauthn.generate_registration_options(
            rp_id=self.domaine,
            rp_name="Rétro",
            user_name=identifiant,
            user_display_name=identifiant,
            user_id=identifiant_passkey,
            timeout=DUREE_DEFI * 1000,
            exclude_credentials=existantes,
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
        return self.defis.garder(Defi(usage, options.challenge, **contexte)), json

    def _passkeys(self, utilisateur: int) -> list[PublicKeyCredentialDescriptor]:
        with self.ouvrir() as cnx:
            lignes = cnx.execute("SELECT identifiant_cle FROM passkeys WHERE utilisateur_id = ?", (utilisateur,)).fetchall()
        return [PublicKeyCredentialDescriptor(id=identifiant) for (identifiant,) in lignes]

    def _verifier_nouvelle(self, defi: Defi, reponse: dict[str, Any]) -> VerifiedRegistration:
        return webauthn.verify_registration_response(
            credential=reponse,
            expected_challenge=defi.valeur,
            expected_rp_id=self.domaine,
            expected_origin=self.origine,
            require_user_verification=True,
            supported_pub_key_algs=ALGORITHMES,
        )

    def _ajouter_passkey(self, cnx: sqlite3.Connection, utilisateur: int, cle: VerifiedRegistration) -> int:
        if cnx.execute("SELECT 1 FROM passkeys WHERE identifiant_cle = ?", (cle.credential_id,)).fetchone():
            raise Refus("Cette passkey est déjà enregistrée.", 409)
        nom = GESTIONNAIRES.get(cle.aaguid, "Passkey")
        return cnx.execute(
            "INSERT INTO passkeys (utilisateur_id, identifiant_cle, cle_publique, compteur, creee_le, nom) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (utilisateur, cle.credential_id, cle.credential_public_key, cle.sign_count, date(), nom),
        ).lastrowid

    # Inscription

    def inscription_ouverte(self) -> bool:
        """Un seul compte tant que les véhicules n'ont pas de propriétaire : un second verrait ceux du premier (#19)."""
        with self.ouvrir() as cnx:
            return not cnx.execute("SELECT 1 FROM utilisateurs").fetchone()

    def commencer_inscription(self) -> tuple[str, dict[str, Any]]:
        if not self.inscription_ouverte():
            raise Refus("Un compte existe déjà : connectez-vous.")
        identifiant = "retro-" + "".join(secrets.choice(ALPHABET) for _ in range(6))
        return self._demander_passkey("inscription", identifiant=identifiant, identifiant_passkey=secrets.token_bytes(64))

    def terminer_inscription(self, jeton: str | None, reponse: dict[str, Any]) -> str:
        """Crée le compte et sa passkey, puis ouvre une session."""
        defi = self.defis.consommer("inscription", jeton)
        cle = self._verifier_nouvelle(defi, reponse)
        with self.modifier() as cnx:
            if cnx.execute("SELECT 1 FROM utilisateurs").fetchone():
                raise Refus("Un compte existe déjà : connectez-vous.")
            utilisateur = cnx.execute(
                "INSERT INTO utilisateurs (identifiant, identifiant_passkey, cree_le) VALUES (?, ?, ?)",
                (defi.identifiant, defi.identifiant_passkey, date()),
            ).lastrowid
            return self._ouvrir_session(cnx, utilisateur, self._ajouter_passkey(cnx, utilisateur, cle))

    # Connexion

    def commencer_connexion(self, session: Session | None = None) -> tuple[str, dict[str, Any]]:
        """Avec une session déjà ouverte, sert à confirmer que c'est toujours la même personne."""
        utilisateur = session.utilisateur if session else None
        options = webauthn.generate_authentication_options(
            rp_id=self.domaine,
            timeout=DUREE_DEFI * 1000,
            allow_credentials=self._passkeys(utilisateur) if session else None,
            user_verification=UserVerificationRequirement.REQUIRED,
        )
        return self.defis.garder(Defi("connexion", options.challenge, utilisateur)), options_to_json_dict(options)

    def terminer_connexion(self, jeton: str | None, reponse: dict[str, Any]) -> str:
        defi = self.defis.consommer("connexion", jeton)
        cle = webauthn.helpers.parse_authentication_credential_json(reponse)
        with self.modifier() as cnx:  # deux connexions simultanées ne lisent pas le même compteur
            ligne = cnx.execute(
                "SELECT passkeys.id, utilisateur_id, identifiant_passkey, cle_publique, compteur FROM passkeys "
                "JOIN utilisateurs ON utilisateurs.id = utilisateur_id WHERE identifiant_cle = ?",
                (cle.raw_id,),
            ).fetchone()
            if not ligne:
                raise Refus("Cette passkey ne correspond à aucun compte Rétro.")
            passkey, utilisateur, identifiant_passkey, cle_publique, compteur = ligne
            if defi.utilisateur not in (None, utilisateur):
                raise Refus("Cette passkey est celle d'un autre compte.")
            # La bibliothèque ne vérifie pas que la passkey désigne bien ce compte. L'appareil peut ne pas
            # le préciser quand la demande indiquait déjà les passkeys attendues.
            designe = cle.response.user_handle
            if designe != identifiant_passkey and not (designe is None and defi.utilisateur):
                raise ValueError("compte différent de celui de la passkey")
            verifiee = webauthn.verify_authentication_response(
                credential=cle,
                expected_challenge=defi.valeur,
                expected_rp_id=self.domaine,
                expected_origin=self.origine,
                credential_public_key=cle_publique,
                credential_current_sign_count=compteur,
                require_user_verification=True,
            )
            cnx.execute(
                "UPDATE passkeys SET compteur = ?, utilisee_le = ? WHERE id = ?", (verifiee.new_sign_count, date(), passkey)
            )
            return self._ouvrir_session(cnx, utilisateur, passkey)

    # Sessions

    def _ouvrir_session(self, cnx: sqlite3.Connection, utilisateur: int, passkey: int) -> str:
        jeton, maintenant = secrets.token_urlsafe(32), int(time.time())
        cnx.execute("DELETE FROM sessions WHERE ouverte_le <= ?", (maintenant - DUREE_SESSION,))
        cnx.execute(
            "INSERT INTO sessions (empreinte, utilisateur_id, ouverte_le, utilisee_le, passkey_id) VALUES (?, ?, ?, ?, ?)",
            (empreinte(jeton.encode()), utilisateur, maintenant, maintenant, passkey),
        )
        return jeton

    def session(self, jeton: str | None) -> Session | None:
        """Session ouverte avec ce jeton, ou None si elle est inconnue, fermée ou trop ancienne."""
        with self.ouvrir() as cnx:
            return self._lire_session(cnx, jeton)

    def _lire_session(self, cnx: sqlite3.Connection, jeton: str | None) -> Session | None:
        maintenant, cle = int(time.time()), empreinte((jeton or "").encode())
        ligne = cnx.execute(
            "SELECT utilisateur_id, passkey_id, ouverte_le, utilisee_le FROM sessions "
            "WHERE empreinte = ? AND ouverte_le > ? AND utilisee_le > ?",
            (cle, maintenant - DUREE_SESSION, maintenant - DUREE_INACTIVITE),
        ).fetchone()
        if not ligne:
            return None
        utilisateur, passkey, ouverte_le, utilisee_le = ligne
        if maintenant - utilisee_le >= PRECISION_UTILISATION:
            try:
                cnx.execute("UPDATE sessions SET utilisee_le = ? WHERE empreinte = ?", (maintenant, cle))
            except sqlite3.DatabaseError as exc:
                # Disque plein, par exemple : l'historique reste consultable (ENF-11)
                journal.warning("Utilisation de la session non notée : %s", exc)
        return Session(utilisateur, passkey, confirmee=maintenant - ouverte_le < DUREE_CONFIRMATION)

    def fermer_session(self, jeton: str | None) -> None:
        if jeton:
            with self.ouvrir() as cnx:
                cnx.execute("DELETE FROM sessions WHERE empreinte = ?", (empreinte(jeton.encode()),))

    # Gestion du compte (EF-47)

    def compte(self, session: Session) -> dict[str, Any]:
        with self.ouvrir() as cnx:
            identifiant, codes_gardes, codes = cnx.execute(
                "SELECT identifiant, codes_gardes, (SELECT COUNT(*) FROM codes_recuperation "
                "WHERE utilisateur_id = utilisateurs.id AND utilise_le IS NULL) FROM utilisateurs WHERE id = ?",
                (session.utilisateur,),
            ).fetchone()
            passkeys = cnx.execute(
                "SELECT id, nom, creee_le, utilisee_le FROM passkeys WHERE utilisateur_id = ? ORDER BY id", (session.utilisateur,)
            ).fetchall()
        return {
            "identifiant": identifiant,
            "confirme": session.confirmee,
            "codesRestants": codes,
            "codesGardes": bool(codes_gardes),
            "passkeys": [
                {"id": numero, "nom": nom, "creeeLe": creee_le, "utiliseeLe": utilisee_le, "actuelle": numero == session.passkey}
                for numero, nom, creee_le, utilisee_le in passkeys
            ],
        }

    def commencer_ajout(self, jeton_session: str | None) -> tuple[str, dict[str, Any]]:
        with self.modifier_compte(jeton_session) as (_, session):
            pass
        return self._demander_passkey("ajout", utilisateur=session.utilisateur)

    def terminer_ajout(self, jeton_session: str | None, jeton: str | None, reponse: dict[str, Any]) -> None:
        defi = self.defis.consommer("ajout", jeton)
        cle = self._verifier_nouvelle(defi, reponse)
        # Déjà confirmé au début de l'ajout, il y a quelques minutes au plus
        with self.modifier_compte(jeton_session, confirmee=False) as (cnx, session):
            if session.utilisateur != defi.utilisateur:
                raise Refus("La demande a expiré. Réessayez.")
            self._ajouter_passkey(cnx, session.utilisateur, cle)

    def renommer_passkey(self, jeton_session: str | None, passkey: int, nom: str) -> None:
        with self.modifier_compte(jeton_session) as (cnx, session):
            if not cnx.execute(
                "UPDATE passkeys SET nom = ? WHERE id = ? AND utilisateur_id = ?", (nom, passkey, session.utilisateur)
            ).rowcount:
                raise Refus("Cette passkey n'existe plus.", 404)

    def supprimer_passkey(self, jeton_session: str | None, passkey: int) -> None:
        """Ferme aussi les autres sessions : l'appareil perdu ou volé est peut-être encore connecté."""
        with self.modifier_compte(jeton_session) as (cnx, session):
            # Il reste ainsi toujours une passkey, et elle marche : les autres sont peut-être perdues
            if passkey == session.passkey:
                raise Refus("C'est la passkey de cette connexion. Pour la supprimer, connectez-vous avec une autre.", 409)
            if not cnx.execute(
                "DELETE FROM passkeys WHERE id = ? AND utilisateur_id = ?", (passkey, session.utilisateur)
            ).rowcount:
                raise Refus("Cette passkey n'existe plus.", 404)
            cnx.execute(
                "DELETE FROM sessions WHERE utilisateur_id = ? AND empreinte != ?",
                (session.utilisateur, empreinte((jeton_session or "").encode())),
            )

    # Codes de récupération (EF-48)
    # Le navigateur crée les codes et en tire des « preuves » (site/src/donnees/codes.ts) : le serveur ne voit
    # jamais un code, qui ouvrira aussi la clé des positions (#37).

    def remplacer_codes(self, jeton_session: str | None, preuves: list[bytes]) -> None:
        with self.modifier_compte(jeton_session) as (cnx, session):
            cnx.execute("DELETE FROM codes_recuperation WHERE utilisateur_id = ?", (session.utilisateur,))
            cnx.executemany(
                "INSERT INTO codes_recuperation (empreinte, utilisateur_id) VALUES (?, ?)",
                [(empreinte(preuve), session.utilisateur) for preuve in preuves],
            )
            cnx.execute("UPDATE utilisateurs SET codes_gardes = 0 WHERE id = ?", (session.utilisateur,))

    def garder_codes(self, jeton_session: str | None, preuve: bytes) -> None:
        """L'utilisateur a mis en lieu sûr les codes dont celui-ci fait partie. D'ici là, le site lui rappelle d'en créer."""
        with self.modifier_compte(jeton_session, confirmee=False) as (cnx, session):
            if not cnx.execute(
                "SELECT 1 FROM codes_recuperation WHERE empreinte = ? AND utilisateur_id = ?",
                (empreinte(preuve), session.utilisateur),
            ).fetchone():
                raise Refus("Ces codes ont été remplacés par de nouveaux.", 409)
            cnx.execute("UPDATE utilisateurs SET codes_gardes = 1 WHERE id = ?", (session.utilisateur,))

    def commencer_recuperation(self, preuve: bytes, adresse: str) -> tuple[str, dict[str, Any]]:
        self.essais.verifier(adresse)
        with self.ouvrir() as cnx:
            ligne = cnx.execute(
                "SELECT utilisateur_id FROM codes_recuperation WHERE empreinte = ? AND utilise_le IS NULL", (empreinte(preuve),)
            ).fetchone()
        if not ligne:
            self.essais.noter(adresse)
            raise Refus(CODE_REFUSE)
        return self._demander_passkey("recuperation", utilisateur=ligne[0], code=empreinte(preuve))

    def terminer_recuperation(self, jeton: str | None, reponse: dict[str, Any]) -> str:
        """Échange un code contre une nouvelle passkey. Le code n'est utilisé qu'une fois la passkey créée."""
        defi = self.defis.consommer("recuperation", jeton)
        cle = self._verifier_nouvelle(defi, reponse)
        with self.modifier() as cnx:
            if not cnx.execute(
                "UPDATE codes_recuperation SET utilise_le = ? WHERE empreinte = ? AND utilise_le IS NULL", (date(), defi.code)
            ).rowcount:
                raise Refus(CODE_REFUSE)
            passkey = self._ajouter_passkey(cnx, defi.utilisateur, cle)
            cnx.execute("DELETE FROM sessions WHERE utilisateur_id = ?", (defi.utilisateur,))
            return self._ouvrir_session(cnx, defi.utilisateur, passkey)

    # Suppression

    def tout_supprimer(self) -> None:
        """Supprime le compte, ses passkeys, ses codes et ses sessions. Les relevés sont gardés."""
        with self.modifier() as cnx:
            for table in ("sessions", "codes_recuperation", "passkeys", "utilisateurs"):
                cnx.execute(f"DELETE FROM {table}")


def main() -> int:
    reglages = Reglages.depuis_environnement()
    if not reglages.base.exists():
        print(f"Aucune base dans {reglages.base} : il n'y a pas de compte à supprimer.")
        return 1
    print("Le compte Rétro, ses passkeys et ses codes vont être supprimés. Les relevés de la voiture sont gardés.")
    if input("Tapez « oui » pour confirmer : ").strip().lower() != "oui":
        print("Rien n'a été supprimé.")
        return 1
    Comptes(reglages.base, reglages.origine).tout_supprimer()
    print("Compte supprimé. Ouvrez Rétro pour en créer un autre tout de suite : il appartient au premier qui s'inscrit.")
    print("Supprimez aussi l'ancienne passkey « Rétro » de votre appareil, qui continuerait à la proposer.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
