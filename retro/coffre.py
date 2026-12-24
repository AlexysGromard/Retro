"""Accès My Renault enregistré : chiffré, avec une clé rangée ailleurs (ENF-02).

Le fichier contient le jeton de session Renault, jamais le mot de passe. Il indique le nom de la clé qui l'ouvre,
et une copie de ce fichier ne sert à rien sans elle. Chaque enregistrement crée une clé neuve, puis supprime la
précédente. Comme pour les clés SSH, un fichier lisible par d'autres utilisateurs est refusé.
"""

import fcntl
import json
import logging
import os
import re
import secrets
import stat
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

journal = logging.getLogger("retro.coffre")

NOM_DE_CLE = re.compile(r"[0-9a-f]{16}")
RECONNEXION = "refaites la connexion (python -m retro.connexion)"


class CoffreError(Exception):
    pass


def enregistrer(chemin: Path, texte: str) -> None:
    """Remplace le fichier d'un seul coup : après une coupure, on retrouve l'ancien ou le nouveau, entier."""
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
    """Sur Mac, Time Machine copierait la clé avec l'accès qu'elle ouvre. Une clé perdue se remplace, elle."""
    if sys.platform != "darwin":
        return
    try:
        subprocess.run(["/usr/bin/tmutil", "addexclusion", str(dossier)], check=True, capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        journal.warning("Excluez vous-même %s des sauvegardes de l'ordinateur : il contient la clé de l'accès.", dossier)


def lire_prive(chemin: Path) -> str:
    if chemin.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise CoffreError(f"{chemin} est lisible par d'autres utilisateurs. Corrigez avec « chmod 600 {chemin} ».")
    return chemin.read_text(encoding="utf-8")


@dataclass(frozen=True)
class Coffre:
    chemin: Path
    cles: Path  # dossier

    def preparer(self) -> None:
        """Échoue si un accès ne pourrait pas être enregistré, pour le savoir avant de demander un mot de passe."""
        premiere_fois = not self.cles.exists()
        for dossier in (self.chemin.parent, self.cles):
            dossier.mkdir(mode=0o700, parents=True, exist_ok=True)
            if not os.access(dossier, os.W_OK | os.X_OK):
                raise PermissionError(f"Impossible d'écrire dans {dossier}.")
        if premiere_fois:
            exclure_des_sauvegardes(self.cles)

    def lire(self) -> dict:
        """Accès enregistré. S'il date d'avant le chiffrement, il est chiffré au passage."""
        if not self.chemin.exists():
            raise CoffreError(f"{self.chemin} introuvable : lancez d'abord la connexion (python -m retro.connexion).")
        with self._verrou():
            return self._lire()

    def ecrire(self, contenu: dict) -> None:
        self.preparer()
        with self._verrou():
            self._ecrire(contenu)

    def attribuer(self, compte: str) -> None:
        """Note à qui appartient un accès enregistré avant que Rétro accepte plusieurs comptes."""
        with self._verrou():
            contenu = self._lire()
            if "compte" not in contenu:  # une connexion a pu avoir lieu entre-temps
                self._ecrire(contenu | {"compte": compte})

    def changer_cle(self) -> None:
        if not self.chemin.exists():
            raise CoffreError(f"Aucun accès My Renault dans {self.chemin}.")
        with self._verrou():
            self._ecrire(self._lire())

    @contextmanager
    def _verrou(self) -> Iterator[None]:
        """Un seul processus à la fois : la collecte, la connexion et le changement de clé peuvent se croiser."""
        dossier = os.open(self.chemin.parent, os.O_RDONLY)
        try:
            fcntl.flock(dossier, fcntl.LOCK_EX)
            yield
        finally:
            os.close(dossier)

    def _lire(self) -> dict:
        try:
            contenu = json.loads(lire_prive(self.chemin))
            if "chiffre" in contenu:
                acces = json.loads(self._ouvrir(contenu["cle"]).decrypt(contenu["chiffre"]))
                if contenu.get("ancienne"):  # une coupure a pu empêcher sa suppression
                    with suppress(OSError):
                        self._fichier_de_cle(contenu["ancienne"]).unlink(missing_ok=True)
                return acces
            contenu["login_token"]
        except InvalidToken as exc:
            raise CoffreError(f"{self.chemin} ne s'ouvre pas avec sa clé : {RECONNEXION}.") from exc
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise CoffreError(f"{self.chemin} est illisible ({type(exc).__name__}) : {RECONNEXION}.") from exc
        self.preparer()
        self._ecrire(contenu)
        journal.warning(
            "L'accès My Renault était enregistré en clair : il est maintenant chiffré. Si le dossier %s a déjà été copié "
            "ou sauvegardé, suivez « Si un accès est volé » dans le README.",
            self.chemin.parent,
        )
        return contenu

    def _ecrire(self, contenu: dict) -> None:
        ancienne = self._cle_actuelle()
        nom, cle = secrets.token_hex(8), Fernet.generate_key()
        enregistrer(self.cles / nom, cle.decode())
        try:
            chiffre = Fernet(cle).encrypt(json.dumps(contenu).encode()).decode()
            enregistrer(self.chemin, json.dumps({"cle": nom, "ancienne": ancienne and ancienne.name, "chiffre": chiffre}))
        except OSError:
            (self.cles / nom).unlink()
            raise
        if ancienne:
            ancienne.unlink(missing_ok=True)

    def _cle_actuelle(self) -> Path | None:
        """Clé de l'accès qui va être remplacé, même si elle est perdue ou abîmée."""
        try:
            return self._fichier_de_cle(json.loads(self.chemin.read_text(encoding="utf-8"))["cle"])
        except (OSError, ValueError, TypeError, KeyError):
            return None

    def _fichier_de_cle(self, nom: str) -> Path:
        if not NOM_DE_CLE.fullmatch(nom):  # un nom trafiqué désignerait un autre fichier, qui serait supprimé
            raise ValueError("nom de clé inattendu")
        return self.cles / nom

    def _ouvrir(self, nom: str) -> Fernet:
        cle = self._fichier_de_cle(nom)
        if not cle.exists():
            raise CoffreError(f"Clé {cle} introuvable : remettez-la en place, ou {RECONNEXION}.")
        try:
            return Fernet(lire_prive(cle))
        except (OSError, ValueError) as exc:
            raise CoffreError(f"Clé {cle} illisible ou abîmée : remettez-la en place, ou {RECONNEXION}.") from exc
