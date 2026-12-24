"""Accès My Renault enregistrés : chiffrés, avec une clé rangée ailleurs (ENF-02).

La base contient les jetons de session Renault, jamais le mot de passe. Le site les chiffre avec une clé publique, qui
ne permet pas de les relire. Seul le collecteur a la clé privée, dans un dossier à part : ni une copie de la base ni un
site piraté n'ouvrent les accès déjà enregistrés. Qui peut modifier la base peut en revanche y mettre sa propre clé, et lire
ceux des connexions suivantes. Comme pour les clés SSH, une clé lisible par d'autres utilisateurs est refusée.

Chiffrement HPKE (RFC 9180) : https://cryptography.io/en/latest/hazmat/primitives/hpke/
"""

import hashlib
import json
import logging
import os
import re
import sqlite3
import stat
import subprocess
import sys
from contextlib import closing, suppress
from dataclasses import dataclass
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hpke
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey

journal = logging.getLogger("retro.coffre")

SUITE = hpke.Suite(hpke.KEM.X25519, hpke.KDF.HKDF_SHA256, hpke.AEAD.AES_256_GCM)
NOM_DE_CLE = re.compile(r"[0-9a-f]{32}")
# Clés d'une version précédente, qui gardait un seul accès dans secrets/renault.json
ANCIENNE_CLE = re.compile(r"[0-9a-f]{16}")


class CoffreError(Exception):
    pass


def nommer(publique: bytes) -> str:
    return hashlib.sha256(publique).hexdigest()[:32]


def contexte(compte: str) -> bytes:
    """Un accès déplacé dans la base vers un autre compte ne s'ouvre pas."""
    return b"retro acces v1 " + compte.encode()


def chiffrer(publique: bytes, compte: str, acces: dict) -> bytes:
    return SUITE.encrypt(json.dumps(acces).encode(), X25519PublicKey.from_public_bytes(publique), info=contexte(compte))


def enregistrer(chemin: Path, texte: str) -> None:
    """Crée le fichier d'un seul coup : après une coupure, il est entier ou absent."""
    provisoire = chemin.with_suffix(".tmp")
    # Fichier créé directement avec les droits 600 : jamais lisible par d'autres
    fd = os.open(provisoire, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            os.fchmod(f.fileno(), 0o600)  # avant d'écrire, s'il restait d'une coupure avec d'autres droits
            f.write(texte)
            f.flush()
            os.fsync(f.fileno())
        os.replace(provisoire, chemin)
    except OSError:
        provisoire.unlink(missing_ok=True)
        raise
    with suppress(OSError):  # le remplacement est fait ; certains disques ne savent pas le confirmer
        dossier = os.open(chemin.parent, os.O_RDONLY)
        try:
            os.fsync(dossier)
        finally:
            os.close(dossier)


def exclure_des_sauvegardes(dossier: Path) -> None:
    """Sur Mac, Time Machine copierait la clé avec les accès qu'elle ouvre. Une clé perdue se remplace, elle."""
    if sys.platform != "darwin":
        return
    try:
        subprocess.run(["/usr/bin/tmutil", "addexclusion", str(dossier)], check=True, capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        journal.warning("Excluez vous-même %s des sauvegardes de l'ordinateur : il contient la clé des accès.", dossier)


@dataclass(frozen=True)
class Coffre:
    base: Path
    cles: Path  # dossier

    def preparer(self) -> None:
        """Publie une clé si celle du site manque ou ne s'ouvre plus. À appeler par le collecteur : sans clé, le site attend."""
        self._changer(seulement_si_absente=True)
        if anciennes := [f for f in self.cles.iterdir() if ANCIENNE_CLE.fullmatch(f.name)]:
            journal.warning(
                "Un accès My Renault d'une version précédente ne sert plus. Reconnectez-vous sur le site, puis supprimez "
                "le dossier secrets (avec Docker : le volume retro_secrets) et %s.",
                ", ".join(str(f) for f in anciennes),
            )

    def changer_cle(self) -> int:
        """Chiffre tous les accès avec une clé neuve. Renvoie le nombre de ceux qui n'ont pas pu être relus."""
        return self._changer(seulement_si_absente=False)

    def ouvrir(self, compte: str, cle: str, acces: bytes) -> dict:
        try:
            return json.loads(SUITE.decrypt(acces, self._lire_cle(cle), info=contexte(compte)))
        except (InvalidTag, ValueError) as exc:
            raise CoffreError(f"L'accès My Renault du compte {compte} ne s'ouvre pas avec sa clé.") from exc

    def _changer(self, *, seulement_si_absente: bool) -> int:
        premiere_fois = not self.cles.exists()
        self.cles.mkdir(mode=0o700, parents=True, exist_ok=True)
        if premiere_fois:  # peut prendre dix secondes : avant de bloquer la base
            exclure_des_sauvegardes(self.cles)
        perdus = 0
        with closing(sqlite3.connect(self.base, isolation_level=None)) as cnx:
            cnx.execute("PRAGMA secure_delete = ON")
            with cnx:
                cnx.execute("BEGIN IMMEDIATE")  # aucune connexion ne se fait avec la clé qui va être remplacée
                publiee = cnx.execute("SELECT valeur FROM cle_publique").fetchone()
                if seulement_si_absente and publiee and self._utilisable(nommer(publiee[0])):
                    return 0
                publique = self._creer_cle()
                gardees = {nommer(publique)}
                if not seulement_si_absente:
                    lignes = cnx.execute(
                        "SELECT 'connexions_renault', connexions_renault.id, identifiant, cle, acces FROM connexions_renault "
                        "JOIN utilisateurs ON utilisateurs.id = utilisateur_id WHERE acces IS NOT NULL "
                        "UNION ALL SELECT 'fermetures', id, compte, cle, acces FROM fermetures"
                    ).fetchall()
                    for table, numero, compte, cle, acces in lignes:
                        try:
                            neuf = chiffrer(publique, compte, self.ouvrir(compte, cle, acces))
                        except (CoffreError, OSError) as exc:
                            perdus += 1
                            gardees.add(cle)
                            journal.warning("%s", exc)
                            continue
                        cnx.execute(
                            f"UPDATE {table} SET cle = ?, acces = ? WHERE id = ?", (nommer(publique), neuf, numero)
                        )
                cnx.execute("INSERT OR REPLACE INTO cle_publique (id, valeur) VALUES (1, ?)", (publique,))
                # Une clé absente peut être remise en place : les accès qu'elle ouvre ne sont ni effacés ni oubliés
                inutiles = [] if seulement_si_absente else [
                    f for f in self.cles.iterdir() if NOM_DE_CLE.fullmatch(f.name) and f.name not in gardees
                ]
            # L'ancienne clé a pu être copiée : ce qu'elle ouvre ne doit rester ni dans la base, ni dans son journal
            try:
                (reste, *_) = cnx.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
            except sqlite3.DatabaseError as exc:  # le changement est déjà enregistré : l'ancienne clé doit disparaître
                reste = exc
            if reste:
                journal.warning("Le journal de la base garde une copie des anciens accès : relancez cette commande.")
            # Une fois le changement enregistré : après une coupure, il reste toujours de quoi ouvrir les accès
            for fichier in inutiles:
                fichier.unlink(missing_ok=True)
        return perdus

    def _creer_cle(self) -> bytes:
        privee = X25519PrivateKey.generate()
        publique = privee.public_key().public_bytes_raw()
        enregistrer(self._fichier(nommer(publique)), privee.private_bytes_raw().hex())
        return publique

    def _fichier(self, nom: str) -> Path:
        if not NOM_DE_CLE.fullmatch(nom):  # un nom trafiqué dans la base désignerait un autre fichier
            raise CoffreError("Nom de clé inattendu dans la base.")
        return self.cles / nom

    def _utilisable(self, nom: str) -> bool:
        try:
            self._lire_cle(nom)
            return True
        except CoffreError:
            return False

    def _lire_cle(self, nom: str) -> X25519PrivateKey:
        chemin = self._fichier(nom)
        try:
            if chemin.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
                raise CoffreError(f"{chemin} est lisible par d'autres utilisateurs. Corrigez avec « chmod 600 {chemin} ».")
            privee = X25519PrivateKey.from_private_bytes(bytes.fromhex(chemin.read_text(encoding="utf-8")))
            if nommer(privee.public_key().public_bytes_raw()) != nom:
                raise ValueError("autre clé")
            return privee
        except (OSError, ValueError) as exc:
            raise CoffreError(f"Clé {chemin} introuvable ou abîmée : remettez-la en place, ou reconnectez-vous sur le site.") from exc
