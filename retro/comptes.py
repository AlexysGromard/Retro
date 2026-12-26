"""Comptes Rétro : passkeys, codes de récupération et sessions, sans mot de passe ni adresse e-mail (EF-40, ENF-08).

La base ne garde que la clé publique de chaque passkey et l'empreinte des codes et des sessions :
une copie de la base ne permet pas de se connecter.

    uv run python -m retro.comptes   # crée un code de secours, si les passkeys et les codes sont perdus
"""

import hashlib
import logging
import secrets
import sqlite3
import sys
import time
from calendar import monthrange
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import webauthn
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from webauthn.helpers import options_to_json_dict
from webauthn.helpers.cose import COSEAlgorithmIdentifier
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)
from webauthn.registration.verify_registration_response import VerifiedRegistration

from retro.base import Base, creer, preparer_connexion
from retro.commandes import Commande, demander
from retro.defis import DEMANDES_MAXIMUM, DEMANDES_PAR_RESEAU, DUREE_DEFI, TROP_DE_DEMANDES, Defi, Defis, Essais, Refus, Usage
from retro.positions import Protection, ajouter_enveloppe, chiffrer, decrire, encoder
from retro.reglages import Reglages

journal = logging.getLogger("retro.comptes")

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
# Rien ne prouve qu'une passkey vient d'un vrai appareil : sans limites, un robot remplirait le disque.
# Une clé RSA de 4096 bits tient en 540 octets, et la norme limite l'identifiant à 1023.
PASSKEYS_MAXIMUM, TAILLE_PASSKEY = 20, 1023
ALGORITHMES = [COSEAlgorithmIdentifier.ECDSA_SHA_256, COSEAlgorithmIdentifier.RSASSA_PKCS1_v1_5_SHA_256]
# Sans lettres ni chiffres qui se confondent à la lecture
ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"
ALPHABET_CODES = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # le même que dans site/src/donnees/codes.ts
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
        self.demandes = Essais(DEMANDES_MAXIMUM, DUREE_DEFI, TROP_DE_DEMANDES)
        self.demandes_reseau = Essais(DEMANDES_PAR_RESEAU, DUREE_DEFI, TROP_DE_DEMANDES)
        creer(chemin)
        self.journal_a_vider = True  # Rétro s'est peut-être arrêté juste après un effacement
        self.effacer_perime()
        self.effacer_le_clair()

    @contextmanager
    def ouvrir(self) -> Iterator[sqlite3.Connection]:
        """Connexion où chaque requête est enregistrée aussitôt."""
        with closing(sqlite3.connect(self.chemin, isolation_level=None)) as cnx:
            preparer_connexion(cnx)
            yield cnx

    @contextmanager
    def modifier(self) -> Iterator[sqlite3.Connection]:
        """Plusieurs requêtes enregistrées ensemble ou pas du tout, sans qu'une autre demande s'y glisse."""
        with self.ouvrir() as cnx, cnx:
            cnx.execute("BEGIN IMMEDIATE")
            yield cnx

    @contextmanager
    def modifier_compte(
        self, jeton: str | None, *, confirmee: bool = True, attendu: str | None = None
    ) -> Iterator[tuple[sqlite3.Connection, Session]]:
        """Revérifie la session au moment d'écrire : une récupération du compte vient peut-être de la fermer.

        `attendu` est l'identifiant affiché : la passkey redemandée a pu ouvrir un autre compte.
        """
        with self.modifier() as cnx:
            session = self._lire_session(cnx, jeton)
            if not session:
                raise Refus("Connectez-vous", 401)
            if confirmee and not session.confirmee:
                raise Refus("Confirmez d'abord avec votre passkey.")
            if attendu is not None:
                (ouvert,) = cnx.execute("SELECT identifiant FROM utilisateurs WHERE id = ?", (session.utilisateur,)).fetchone()
                if ouvert != attendu:
                    raise Refus(f"Cette passkey ouvre un autre compte, {ouvert}. Rien n'a été changé.", 409)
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
        return self.defis.garder(Defi(usage, options.challenge, **contexte)), options_to_json_dict(options)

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
        if max(len(cle.credential_id), len(cle.credential_public_key)) > TAILLE_PASSKEY:
            raise ValueError("passkey trop grosse")
        if cnx.execute("SELECT 1 FROM passkeys WHERE identifiant_cle = ?", (cle.credential_id,)).fetchone():
            raise Refus("Cette passkey est déjà enregistrée.", 409)
        nom = GESTIONNAIRES.get(cle.aaguid, "Passkey")
        return cnx.execute(
            "INSERT INTO passkeys (utilisateur_id, identifiant_cle, cle_publique, compteur, creee_le, nom) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (utilisateur, cle.credential_id, cle.credential_public_key, cle.sign_count, date(), nom),
        ).lastrowid

    def _verifier_place(self, cnx: sqlite3.Connection, utilisateur: int) -> None:
        """Pas après une récupération : sans session, personne ne pourrait faire de la place, et le compte serait perdu."""
        (nombre,) = cnx.execute("SELECT COUNT(*) FROM passkeys WHERE utilisateur_id = ?", (utilisateur,)).fetchone()
        if nombre >= PASSKEYS_MAXIMUM:
            raise Refus(f"Un compte peut avoir {PASSKEYS_MAXIMUM} passkeys au plus. Supprimez-en une d'abord.", 409)

    # Inscription

    def commencer_inscription(self) -> tuple[str, dict[str, Any]]:
        identifiant = "retro-" + "".join(secrets.choice(ALPHABET) for _ in range(6))
        return self._demander_passkey("inscription", identifiant=identifiant, identifiant_passkey=secrets.token_bytes(64))

    def terminer_inscription(self, jeton: str | None, reponse: dict[str, Any], cle_positions: Protection | None = None) -> str:
        """Crée le compte et sa passkey, puis ouvre une session."""
        defi = self.defis.consommer("inscription", jeton)
        cle = self._verifier_nouvelle(defi, reponse)
        with self.modifier() as cnx:
            premier = not cnx.execute("SELECT 1 FROM utilisateurs").fetchone()
            utilisateur = cnx.execute(
                "INSERT INTO utilisateurs (identifiant, identifiant_passkey, cree_le) VALUES (?, ?, ?)",
                (defi.identifiant, defi.identifiant_passkey, date()),
            ).lastrowid
            if premier:  # il reprend les voitures suivies avant que les comptes existent
                cnx.execute("UPDATE vehicules SET utilisateur_id = ? WHERE utilisateur_id IS NULL", (utilisateur,))
            passkey = self._ajouter_passkey(cnx, utilisateur, cle)
            if cle_positions:
                self._creer_cle(cnx, utilisateur, cle_positions.publique)
                self._proteger(cnx, utilisateur, passkey, cle_positions)
            session = self._ouvrir_session(cnx, utilisateur, passkey)
        self.effacer_le_clair()
        return session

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
            identifiant, codes_gardes, cle, mois, code_utilise_le, a_verifier = cnx.execute(
                "SELECT identifiant, codes_gardes, cle_positions, mois_positions, code_utilise_le, "
                "passkeys_a_verifier FROM utilisateurs WHERE id = ?",
                (session.utilisateur,),
            ).fetchone()
            codes, codes_ouvrants = cnx.execute(
                "SELECT COUNT(*), COUNT(enveloppe) FROM codes_recuperation WHERE utilisateur_id = ? AND utilise_le IS NULL",
                (session.utilisateur,),
            ).fetchone()
            passkeys = cnx.execute(
                "SELECT id, nom, creee_le, utilisee_le, par_code, enveloppe IS NOT NULL FROM passkeys WHERE utilisateur_id = ? ORDER BY id",
                (session.utilisateur,),
            ).fetchall()
        ouvre = any(numero == session.passkey and ouvrante for numero, *_, ouvrante in passkeys)
        return {
            "identifiant": identifiant,
            "confirme": session.confirmee,
            "codesRestants": codes,
            "codesGardes": bool(codes_gardes),
            "codesOuvrentPositions": codes_ouvrants > 0,
            "codeUtiliseLe": code_utilise_le,
            # Un code vient de rouvrir le compte : l'appareil perdu ou volé, ou celui d'un voleur, y a peut-être encore accès
            "aVerifier": bool(a_verifier),
            "moisPositions": mois,
            "publique": cle and encoder(cle),
            "positions": "sans_cle" if not cle else "protegees" if ouvre else "autre_passkey",
            "passkeys": [
                {
                    "id": numero,
                    "nom": nom,
                    "creeeLe": creee_le,
                    "utiliseeLe": utilisee_le,
                    "actuelle": numero == session.passkey,
                    "parCode": bool(par_code),
                    "ouvrePositions": bool(ouvrante),
                }
                for numero, nom, creee_le, utilisee_le, par_code, ouvrante in passkeys
            ],
        }

    def commencer_ajout(self, jeton_session: str | None) -> tuple[str, dict[str, Any]]:
        with self.modifier_compte(jeton_session) as (cnx, session):
            self._verifier_place(cnx, session.utilisateur)
        return self._demander_passkey("ajout", utilisateur=session.utilisateur)

    def terminer_ajout(
        self, jeton_session: str | None, jeton: str | None, reponse: dict[str, Any], cle_positions: Protection | None = None
    ) -> None:
        defi = self.defis.consommer("ajout", jeton)
        cle = self._verifier_nouvelle(defi, reponse)
        # Déjà confirmé au début de l'ajout, il y a quelques minutes au plus
        with self.modifier_compte(jeton_session, confirmee=False) as (cnx, session):
            if session.utilisateur != defi.utilisateur:
                raise Refus("La demande a expiré. Réessayez.")
            self._verifier_place(cnx, session.utilisateur)
            passkey = self._ajouter_passkey(cnx, session.utilisateur, cle)
            if cle_positions:
                self._proteger(cnx, session.utilisateur, passkey, cle_positions)

    def renommer_passkey(self, jeton_session: str | None, passkey: int, nom: str) -> None:
        with self.modifier_compte(jeton_session) as (cnx, session):
            if not cnx.execute(
                "UPDATE passkeys SET nom = ? WHERE id = ? AND utilisateur_id = ?", (nom, passkey, session.utilisateur)
            ).rowcount:
                raise Refus("Cette passkey n'existe plus.", 404)

    def supprimer_passkey(self, jeton_session: str | None, passkey: int) -> None:
        with self.modifier_compte(jeton_session) as (cnx, session):
            self._supprimer_passkeys(cnx, session, jeton_session, [passkey])

    def verifier_passkeys(self, jeton_session: str | None, perdues: list[int], gardees: list[int], *, attendu: str) -> None:
        """Après une récupération : supprime les passkeys que l'utilisateur n'a plus, et ne le lui demande plus."""
        with self.modifier_compte(jeton_session, attendu=attendu) as (cnx, session):
            existantes = {n for n, in cnx.execute("SELECT id FROM passkeys WHERE utilisateur_id = ?", (session.utilisateur,))}
            # Un voleur a pu en ajouter une que l'utilisateur n'a pas encore vue
            if existantes != {*perdues, *gardees}:
                raise Refus("Vos passkeys ont changé entre-temps. Regardez à nouveau la liste, puis répondez.", 409)
            if perdues:
                self._supprimer_passkeys(cnx, session, jeton_session, perdues)
            self._passkeys_verifiees(cnx, session.utilisateur)

    def _supprimer_passkeys(self, cnx: sqlite3.Connection, session: Session, jeton_session: str | None, passkeys: list[int]) -> None:
        """Ferme aussi les autres sessions : l'appareil perdu ou volé est peut-être encore connecté."""
        # Il reste ainsi toujours une passkey, et elle marche : les autres sont peut-être perdues
        if session.passkey in passkeys:
            raise Refus("C'est la passkey de cette connexion. Pour la supprimer, connectez-vous avec une autre.", 409)
        for passkey in passkeys:
            if not cnx.execute("DELETE FROM passkeys WHERE id = ? AND utilisateur_id = ?", (passkey, session.utilisateur)).rowcount:
                raise Refus("Cette passkey n'existe plus.", 404)
        cnx.execute(
            "DELETE FROM sessions WHERE utilisateur_id = ? AND empreinte != ?",
            (session.utilisateur, empreinte((jeton_session or "").encode())),
        )
        (restantes,) = cnx.execute("SELECT COUNT(*) FROM passkeys WHERE utilisateur_id = ?", (session.utilisateur,)).fetchone()
        if restantes == 1:
            self._passkeys_verifiees(cnx, session.utilisateur)

    def _passkeys_verifiees(self, cnx: sqlite3.Connection, utilisateur: int) -> None:
        cnx.execute("UPDATE utilisateurs SET passkeys_a_verifier = 0 WHERE id = ?", (utilisateur,))
        cnx.execute("UPDATE passkeys SET par_code = 0 WHERE utilisateur_id = ?", (utilisateur,))

    def supprimer_compte(self, jeton_session: str | None, *, attendu: str, fermer_sessions: bool) -> int:
        """Efface le compte et tout ce qui lui appartient (EF-45). Renvoie son numéro, qui ne sera jamais réutilisé."""
        with self.modifier_compte(jeton_session, attendu=attendu) as (cnx, session):
            if fermer_sessions:
                demander_fermeture(cnx, session.utilisateur)
            cnx.execute(
                "DELETE FROM releves WHERE vehicule_id IN (SELECT id FROM vehicules WHERE utilisateur_id = ?)", (session.utilisateur,)
            )
            cnx.execute("DELETE FROM vehicules WHERE utilisateur_id = ?", (session.utilisateur,))
            # Avec ses passkeys, ses codes, ses sessions et son accès My Renault (ON DELETE CASCADE)
            cnx.execute("DELETE FROM utilisateurs WHERE id = ?", (session.utilisateur,))
        self.vider_journal(compacter=True)
        journal.info("Compte %d supprimé", session.utilisateur)
        return session.utilisateur

    # Carburant (EF-24 et EF-25)

    def choisir_carburant(self, jeton_session: str | None, vehicule: int, carburant: str) -> None:
        with self.modifier_compte(jeton_session, confirmee=False) as (cnx, session):
            cnx.execute("UPDATE vehicules SET carburant = ? WHERE id = ? AND utilisateur_id = ?", (carburant, vehicule, session.utilisateur))

    def corriger_plein(self, jeton_session: str | None, vehicule: int, vu_le: str, correction: bytes | None) -> None:
        """Remplace la correction d'un plein, ou la retire. Le serveur ne sait pas la lire."""
        with self.modifier_compte(jeton_session, confirmee=False) as (cnx, session):
            # Rattachée à un vrai relevé : leur nombre est donc limité, et elle disparaît avec lui
            if not cnx.execute(
                "SELECT 1 FROM releves JOIN vehicules ON vehicules.id = vehicule_id "
                "WHERE vehicule_id = ? AND utilisateur_id = ? AND horodatage = ? AND releves.carburant > 0",
                (vehicule, session.utilisateur, vu_le),
            ).fetchone():
                raise Refus("Ce plein n'existe plus.", 404)
            if correction is None:
                cnx.execute("DELETE FROM pleins WHERE vehicule_id = ? AND vu_le = ?", (vehicule, vu_le))
            else:
                cnx.execute("INSERT OR REPLACE INTO pleins VALUES (?, ?, ?)", (vehicule, vu_le, correction))

    # Commandes (EF-31 et EF-32)

    def commander(self, jeton_session: str | None, vehicule: int, commande: Commande) -> int:
        """Demande au collecteur d'envoyer cette commande à la voiture. Renvoie le numéro de la demande."""
        with self.modifier_compte(jeton_session, confirmee=False) as (cnx, session):
            if not cnx.execute("SELECT 1 FROM vehicules WHERE id = ? AND utilisateur_id = ?", (vehicule, session.utilisateur)).fetchone():
                raise Refus("Véhicule inconnu", 404)
            return demander(cnx, vehicule, commande)

    # Durée de conservation (ENF-34)

    def choisir_duree(self, jeton_session: str | None, mois: int, *, attendu: str, affichee: int) -> None:
        """Change la durée de conservation des trajets. Une durée plus courte les efface aussitôt, sans retour possible.

        `affichee` est la durée que l'utilisateur voyait : le site ne le prévient que si la nouvelle est plus courte.
        """
        with self.modifier_compte(jeton_session, attendu=attendu) as (cnx, session):
            (actuelle,) = cnx.execute("SELECT mois_positions FROM utilisateurs WHERE id = ?", (session.utilisateur,)).fetchone()
            if actuelle != affichee:
                raise Refus(f"La durée a été changée ailleurs : elle est de {actuelle} mois. Rien n'a été effacé.", 409)
            cnx.execute("UPDATE utilisateurs SET mois_positions = ? WHERE id = ?", (mois, session.utilisateur))
            efface = effacer_au_dela(cnx, session.utilisateur)
        if efface:
            self.vider_journal()
            self.effacer_le_clair()

    def effacer_perime(self) -> None:
        """Efface les trajets qui dépassent la durée choisie, et les sessions finies. Rappelé régulièrement (retro/api.py)."""
        for compteur in (self.essais, self.demandes, self.demandes_reseau):
            compteur.oublier()
        maintenant = int(time.time())
        try:
            with self.modifier() as cnx:
                cnx.execute(
                    "DELETE FROM sessions WHERE ouverte_le <= ? OR utilisee_le <= ?",
                    (maintenant - DUREE_SESSION, maintenant - DUREE_INACTIVITE),
                )
                comptes = cnx.execute("SELECT id FROM utilisateurs").fetchall()
                efface = sum(effacer_au_dela(cnx, utilisateur) for utilisateur, in comptes)
            if efface or self.journal_a_vider:
                self.vider_journal()
        except sqlite3.DatabaseError as exc:
            journal.warning("Base indisponible (%s) : les anciens trajets seront effacés plus tard.", exc)

    def vider_journal(self, *, compacter: bool = False) -> bool:
        """Le fichier -wal de SQLite garde sinon une copie de ce qui vient d'être effacé. Faux s'il peut en rester.

        Compacter retire aussi ce qu'une ancienne version de Rétro avait supprimé sans l'effacer du fichier.
        """
        self.journal_a_vider, compacte = False, True
        if compacter:
            try:
                with self.ouvrir() as cnx:
                    cnx.execute("PRAGMA temp_store = MEMORY")  # aucune copie de la base ailleurs sur le disque
                    cnx.execute("VACUUM")
            except sqlite3.DatabaseError as exc:
                compacte = False
                journal.warning("La base n'a pas pu être compactée (%s) : d'anciennes données supprimées peuvent y rester.", exc)
        try:
            with self.ouvrir() as cnx:
                occupe, *_ = cnx.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        except sqlite3.DatabaseError as exc:
            occupe = exc
        if occupe:
            self.journal_a_vider = True
            journal.warning("Le journal de la base n'a pas pu être vidé : nouvel essai dans quelques minutes.")
        return compacte and not occupe

    # Clé des positions (retro/positions.py)
    # Le navigateur la crée, puis en confie une copie par passkey et par code : des « enveloppes », que le serveur garde
    # sans pouvoir les ouvrir. Il ne reçoit jamais ce qui les ouvre.

    def cle(self, session: Session) -> dict[str, str | None]:
        """Clé publique du compte, et l'enveloppe que la passkey de cette session ouvre."""
        with self.ouvrir() as cnx:
            return decrire(
                *cnx.execute(
                    "SELECT cle_positions, enveloppe FROM passkeys JOIN utilisateurs ON utilisateurs.id = utilisateur_id "
                    "WHERE passkeys.id = ?",
                    (session.passkey,),
                ).fetchone()
            )

    def proteger(self, jeton_session: str | None, identifiant_cle: bytes, cle_positions: Protection) -> None:
        """La passkey de cette session ouvrira les positions. Crée la clé du compte s'il n'en a pas encore.

        `identifiant_cle` désigne la passkey qui a servi à fermer l'enveloppe : un autre onglet a pu ouvrir un autre compte.
        """
        with self.modifier_compte(jeton_session) as (cnx, session):
            (actuelle,) = cnx.execute("SELECT identifiant_cle FROM passkeys WHERE id = ?", (session.passkey,)).fetchone()
            if actuelle != identifiant_cle:
                raise Refus("Un autre onglet s'est connecté avec une autre passkey. Rechargez la page.", 409)
            self._creer_cle(cnx, session.utilisateur, cle_positions.publique)
            if not self._proteger(cnx, session.utilisateur, session.passkey, cle_positions):
                raise Refus("Ce compte a déjà une autre clé. Rechargez la page.", 409)
        self.effacer_le_clair()

    def _creer_cle(self, cnx: sqlite3.Connection, utilisateur: int, publique: bytes) -> None:
        """Sans effet si le compte a déjà une clé : la remplacer rendrait ses positions illisibles."""
        if not cnx.execute(
            "UPDATE utilisateurs SET cle_positions = ? WHERE id = ? AND cle_positions IS NULL", (publique, utilisateur)
        ).rowcount:
            return
        lignes = cnx.execute(
            "SELECT releve_id, vehicule_id, latitude, longitude FROM positions_en_clair JOIN releves ON releves.id = releve_id "
            "JOIN vehicules ON vehicules.id = vehicule_id WHERE utilisateur_id = ?",
            (utilisateur,),
        ).fetchall()
        if lignes:
            cnx.executemany(
                "UPDATE releves SET position = ? WHERE id = ?",
                [(chiffrer(publique, vehicule, *lieu), releve) for releve, vehicule, *lieu in lignes],
            )
            cnx.executemany("DELETE FROM positions_en_clair WHERE releve_id = ?", [(releve,) for releve, *_ in lignes])
            marquer(cnx)

    def _proteger(self, cnx: sqlite3.Connection, utilisateur: int, passkey: int, cle_positions: Protection) -> bool:
        """Faux si l'enveloppe contient une autre clé que celle du compte : elle ne servirait à rien."""
        publique, existantes = cnx.execute(
            "SELECT cle_positions, enveloppe FROM passkeys JOIN utilisateurs ON utilisateurs.id = utilisateur_id "
            "WHERE passkeys.id = ? AND utilisateur_id = ?",
            (passkey, utilisateur),
        ).fetchone()
        if publique != cle_positions.publique:
            return False
        cnx.execute(
            "UPDATE passkeys SET enveloppe = ? WHERE id = ?", (ajouter_enveloppe(existantes, cle_positions.enveloppe), passkey)
        )
        return True

    def effacer_le_clair(self) -> None:
        """Retire des fichiers les positions qui viennent d'être chiffrées. Réessayé plus tard si c'est impossible (retro/api.py)."""
        try:
            while marque := self._marque():
                if not self.vider_journal(compacter=True):
                    return
                with self.modifier() as cnx:
                    # Un autre compte a pu créer sa clé pendant ce temps : ses positions restent alors à effacer
                    if self._marque() == marque:
                        cnx.execute("PRAGMA user_version = 0")
        except sqlite3.DatabaseError as exc:
            journal.warning("Base indisponible (%s) : d'anciennes positions seront effacées plus tard.", exc)

    def _marque(self) -> int:
        with self.ouvrir() as cnx:
            return cnx.execute("PRAGMA user_version").fetchone()[0]

    # Codes de récupération (EF-48)
    # Le navigateur crée les codes et en tire des « preuves » (site/src/donnees/codes.ts) : le serveur ne voit
    # jamais un code, qui ouvre aussi la clé des positions.

    def remplacer_codes(
        self, jeton_session: str | None, preuves: list[bytes], publique: bytes | None = None, enveloppes: list[bytes] | None = None
    ) -> None:
        with self.modifier_compte(jeton_session) as (cnx, session):
            (actuelle,) = cnx.execute("SELECT cle_positions FROM utilisateurs WHERE id = ?", (session.utilisateur,)).fetchone()
            if (publique is None) != (enveloppes is None) or publique not in (actuelle, None):
                raise Refus("Ces codes n'ouvriraient pas vos positions. Rechargez la page, puis recommencez.", 409)
            if publique is None:
                # Les nouveaux n'ouvrent pas les positions : les précédents ne rouvrent plus le compte, mais les ouvrent encore
                cnx.execute(
                    "UPDATE codes_recuperation SET utilise_le = COALESCE(utilise_le, ?) WHERE utilisateur_id = ? AND enveloppe IS NOT NULL",
                    (date(), session.utilisateur),
                )
                cnx.execute("DELETE FROM codes_recuperation WHERE utilisateur_id = ? AND enveloppe IS NULL", (session.utilisateur,))
            else:
                cnx.execute("DELETE FROM codes_recuperation WHERE utilisateur_id = ?", (session.utilisateur,))
            cnx.executemany(
                "INSERT INTO codes_recuperation (empreinte, utilisateur_id, enveloppe) VALUES (?, ?, ?)",
                [
                    (empreinte(preuve), session.utilisateur, enveloppe)
                    for preuve, enveloppe in zip(preuves, enveloppes or [None] * len(preuves), strict=True)
                ],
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
                "SELECT utilisateur_id, cle_positions, enveloppe FROM codes_recuperation "
                "JOIN utilisateurs ON utilisateurs.id = utilisateur_id WHERE empreinte = ? AND utilise_le IS NULL",
                (empreinte(preuve),),
            ).fetchone()
        if not ligne:
            self.essais.noter(adresse)
            raise Refus(CODE_REFUSE)
        utilisateur, *cle = ligne
        jeton, options = self._demander_passkey("recuperation", utilisateur=utilisateur, code=empreinte(preuve))
        return jeton, options | {"cle": decrire(*cle)}

    def ouvrir_avec_code(self, session: Session, preuve: bytes) -> dict[str, str | None]:
        """Enveloppe de ce code, pour une passkey qui n'ouvre pas les positions. Le code reste valable."""
        self.essais.verifier(compte := f"compte {session.utilisateur}")
        with self.ouvrir() as cnx:
            ligne = cnx.execute(
                "SELECT cle_positions, enveloppe FROM codes_recuperation JOIN utilisateurs ON utilisateurs.id = utilisateur_id "
                "WHERE empreinte = ? AND utilisateur_id = ?",
                (empreinte(preuve), session.utilisateur),
            ).fetchone()
        if not ligne:
            self.essais.noter(compte)
            raise Refus("Ce code est inconnu, ou il a été remplacé.")
        if not ligne[1]:
            raise Refus("Ce code ouvre votre compte, mais pas vos positions.")
        try:
            with self.modifier() as cnx:
                cnx.execute("UPDATE utilisateurs SET code_utilise_le = ? WHERE id = ?", (date(), session.utilisateur))
        except sqlite3.DatabaseError as exc:
            # Disque plein, par exemple : l'historique reste consultable (ENF-11)
            journal.warning("Utilisation du code non notée : %s", exc)
        return decrire(*ligne)

    def terminer_recuperation(self, jeton: str | None, reponse: dict[str, Any], cle_positions: Protection | None = None) -> str:
        """Échange un code contre une nouvelle passkey. Le code n'est utilisé qu'une fois la passkey créée."""
        defi = self.defis.consommer("recuperation", jeton)
        cle = self._verifier_nouvelle(defi, reponse)
        with self.modifier() as cnx:
            if not cnx.execute(
                "UPDATE codes_recuperation SET utilise_le = ? WHERE empreinte = ? AND utilise_le IS NULL", (date(), defi.code)
            ).rowcount:
                raise Refus(CODE_REFUSE)
            passkey = self._ajouter_passkey(cnx, defi.utilisateur, cle)
            if cle_positions:
                self._proteger(cnx, defi.utilisateur, passkey, cle_positions)
            cnx.execute(
                "UPDATE utilisateurs SET code_utilise_le = ?, passkeys_a_verifier = "
                "(SELECT COUNT(*) > 1 FROM passkeys WHERE utilisateur_id = utilisateurs.id) WHERE id = ?",
                (date(), defi.utilisateur),
            )
            cnx.execute("UPDATE passkeys SET par_code = 1 WHERE id = ?", (passkey,))
            cnx.execute("DELETE FROM sessions WHERE utilisateur_id = ?", (defi.utilisateur,))
            return self._ouvrir_session(cnx, defi.utilisateur, passkey)

    def creer_code_de_secours(self, utilisateur: int) -> str:
        """Code de plus, créé ici et non dans le navigateur : pour qui a accès à l'ordinateur et a perdu tout le reste."""
        code = "".join(secrets.choice(ALPHABET_CODES) for _ in range(25))
        with self.ouvrir() as cnx:
            cnx.execute(
                "INSERT INTO codes_recuperation (empreinte, utilisateur_id) VALUES (?, ?)", (empreinte(prouver(code)), utilisateur)
            )
        return "-".join(code[i : i + 5] for i in range(0, 25, 5))


def marquer(cnx: sqlite3.Connection) -> None:
    """Des positions lisibles viennent d'être retirées : il en reste peut-être une trace à effacer des fichiers.

    C'est un numéro libre de SQLite, enregistré avec le reste, donc gardé après une coupure (effacer_le_clair).
    """
    (marque,) = cnx.execute("PRAGMA user_version").fetchone()
    cnx.execute(f"PRAGMA user_version = {marque + 1}")


def mois_avant(date: datetime, mois: int) -> datetime:
    """Même jour, des mois plus tôt, ou le dernier du mois s'il est plus court."""
    annee, rang = divmod(date.year * 12 + date.month - 1 - mois, 12)
    return date.replace(year=annee, month=rang + 1, day=min(date.day, monthrange(annee, rang + 1)[1]))


def effacer_au_dela(cnx: sqlite3.Connection, utilisateur: int) -> int:
    """Au-delà de la durée choisie, ne garde qu'un kilométrage par jour (UTC), sans heure. Renvoie le nombre de relevés touchés.

    Une voiture garée depuis longtemps garde sa position : elle est encore vérifiée à chaque relevé.
    """
    (mois,) = cnx.execute("SELECT mois_positions FROM utilisateurs WHERE id = ?", (utilisateur,)).fetchone()
    limite = mois_avant(datetime.fromtimestamp(time.time(), UTC), mois).isoformat(timespec="seconds")
    # « horodatage < limite » se déduit de la seconde condition, mais permet de se servir de l'index
    anciens = (
        "SELECT releves.id FROM releves JOIN vehicules ON vehicules.id = vehicule_id "
        "WHERE utilisateur_id = :utilisateur AND horodatage < :limite AND verifie_le < :limite"
    )
    valeurs = {"utilisateur": utilisateur, "limite": limite}
    supprimes = cnx.execute(
        f"DELETE FROM releves WHERE id IN ({anciens}) AND (COALESCE(kilometrage, 0) <= 0 OR EXISTS ("  # zéro : valeur manquante
        "SELECT 1 FROM releves AS suivant WHERE suivant.vehicule_id = releves.vehicule_id AND suivant.id > releves.id "
        # « U » vient après le « T » qui sépare le jour de l'heure : le reste de la journée
        "AND suivant.horodatage BETWEEN releves.horodatage AND substr(releves.horodatage, 1, 10) || 'U' "
        "AND suivant.kilometrage > 0))",
        valeurs,
    ).rowcount
    en_clair = cnx.execute(f"DELETE FROM positions_en_clair WHERE releve_id IN ({anciens})", valeurs).rowcount
    if en_clair:
        marquer(cnx)
    alleges = cnx.execute(
        # À midi : les heures diraient encore quand la voiture est partie et arrivée
        "UPDATE releves SET position = NULL, position_le = NULL, autonomie = NULL, carburant = NULL, "
        "horodatage = substr(horodatage, 1, 10) || :midi, verifie_le = substr(verifie_le, 1, 10) || :midi "
        f"WHERE id IN ({anciens}) AND (COALESCE(position, position_le, autonomie, carburant) IS NOT NULL "
        "OR substr(horodatage, 11) != :midi OR substr(verifie_le, 11) != :midi)",
        valeurs | {"midi": "T12:00:00+00:00"},
    ).rowcount
    corrections = cnx.execute(
        "DELETE FROM pleins WHERE vehicule_id IN (SELECT id FROM vehicules WHERE utilisateur_id = ?) AND NOT EXISTS ("
        "SELECT 1 FROM releves WHERE releves.vehicule_id = pleins.vehicule_id AND horodatage = vu_le AND carburant IS NOT NULL)",
        (utilisateur,),
    ).rowcount
    # Elles disent quand la personne était près de sa voiture
    commandes = cnx.execute(
        "DELETE FROM commandes WHERE demandee_le < unixepoch(:limite) "
        "AND vehicule_id IN (SELECT id FROM vehicules WHERE utilisateur_id = :utilisateur)",
        valeurs,
    ).rowcount
    return supprimes + en_clair + alleges + corrections + commandes


def demander_fermeture(cnx: sqlite3.Connection, utilisateur: int) -> None:
    """Le site ne peut pas relire l'accès : le collecteur demandera à Renault de fermer les sessions."""
    cnx.execute(
        "INSERT INTO fermetures (compte, cle, acces, demandee_le) SELECT identifiant, cle, acces, ? FROM connexions_renault "
        "JOIN utilisateurs ON utilisateurs.id = utilisateur_id WHERE utilisateur_id = ? AND acces IS NOT NULL",
        (int(time.time()), utilisateur),
    )


def prouver(code: str) -> bytes:
    """Valeur que le navigateur tire d'un code (site/src/donnees/codes.ts)."""
    return HKDF(SHA256(), length=32, salt=None, info=b"retro recuperation preuve v1").derive(code.encode())


def choisir_compte(chemin: Path) -> tuple[str, int]:
    """Compte concerné par une commande tapée dans le terminal : identifiant et numéro.

    Demandé même s'il n'y en a qu'un : la personne qui tape la commande n'a peut-être pas encore le sien.
    """
    comptes = []
    if chemin.exists():  # ne pas créer de base pour une faute de frappe
        base = Base(chemin)
        comptes = base.cnx.execute(
            "SELECT id, identifiant, substr(cree_le, 1, 10), "
            "(SELECT group_concat(nom, ', ') FROM passkeys WHERE utilisateur_id = utilisateurs.id), "
            "(SELECT group_concat(modele, ', ') FROM vehicules WHERE utilisateur_id = utilisateurs.id) "
            "FROM utilisateurs ORDER BY id"
        ).fetchall()
        base.fermer()
    if not comptes:
        raise SystemExit(f"Aucun compte Rétro dans {chemin} : créez d'abord le vôtre sur le site.")
    print("Comptes Rétro :")
    for i, (_, identifiant, cree_le, passkeys, voitures) in enumerate(comptes, 1):
        ligne = f"{i}. {identifiant}, créé le {cree_le}, passkeys : {passkeys or 'aucune'}, voitures : {voitures or 'aucune'}"
        # Le nom d'une passkey est libre : il ne doit ni commander le terminal ni imiter une autre ligne
        print("  " + "".join(c for c in ligne if c.isprintable()))
    choix = input("Votre compte (numéro) : ").strip()
    if not (choix.isdecimal() and 1 <= int(choix) <= len(comptes)):
        raise SystemExit("Aucun compte choisi. Si le vôtre n'est pas dans la liste, créez-le d'abord sur le site.")
    utilisateur, identifiant, *_ = comptes[int(choix) - 1]
    return identifiant, utilisateur


def main() -> int:
    reglages = Reglages.depuis_environnement()
    identifiant, utilisateur = choisir_compte(reglages.base)
    code = Comptes(reglages.base, reglages.origine).creer_code_de_secours(utilisateur)
    print(f"Code de récupération du compte {identifiant}, à usage unique :\n\n    {code}\n")
    print("Sur le site, choisissez « J'ai perdu ma passkey » et tapez ce code pour créer une nouvelle passkey.")
    print("Il rouvre le compte et le kilométrage, mais pas les positions : seuls ses passkeys et ses propres codes les ouvrent.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
