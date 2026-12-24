"""Accès My Renault enregistré : chiffré, avec une clé rangée ailleurs (ENF-02).

Le fichier contient le jeton de session Renault, jamais le mot de passe. Une copie de ce fichier ne sert à rien
sans la clé, créée à la première connexion. Comme pour les clés SSH, un fichier lisible par d'autres
utilisateurs est refusé.
"""

import json
import logging
import os
import stat
from dataclasses import dataclass
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

journal = logging.getLogger("retro.coffre")


class CoffreError(Exception):
    pass


def enregistrer(chemin: Path, texte: str) -> None:
    """Remplace le fichier d'un seul coup : une coupure laisse l'ancien intact."""
    chemin.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    provisoire = chemin.with_suffix(".tmp")
    # Fichier créé directement avec les droits 600 : jamais lisible par d'autres
    fd = os.open(provisoire, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(texte)
    os.chmod(provisoire, 0o600)
    os.replace(provisoire, chemin)


def lire_prive(chemin: Path) -> str:
    if chemin.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise CoffreError(f"{chemin} est lisible par d'autres utilisateurs. Corrigez avec « chmod 600 {chemin} ».")
    return chemin.read_text(encoding="utf-8")


@dataclass(frozen=True)
class Coffre:
    chemin: Path
    cle: Path

    def lire(self) -> dict:
        """Accès enregistré. S'il date d'avant le chiffrement, il est chiffré au passage."""
        if not self.chemin.exists():
            raise CoffreError(f"{self.chemin} introuvable : lancez d'abord la connexion (python -m retro.connexion).")
        try:
            contenu = json.loads(lire_prive(self.chemin))
            if "chiffre" in contenu:
                return json.loads(self._cles().decrypt(contenu["chiffre"]))
            contenu["login_token"]
        except InvalidToken as exc:
            raise CoffreError(
                f"{self.chemin} ne s'ouvre pas avec la clé {self.cle} : remettez la bonne clé, "
                "ou refaites la connexion (python -m retro.connexion)."
            ) from exc
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise CoffreError(
                f"{self.chemin} est illisible ({type(exc).__name__}) : refaites la connexion (python -m retro.connexion)."
            ) from exc
        self.ecrire(contenu)
        journal.info("Accès My Renault chiffré : la version en clair est remplacée. Clé : %s", self.cle)
        return contenu

    def ecrire(self, contenu: dict) -> None:
        self.preparer()
        chiffre = self._cles().encrypt(json.dumps(contenu).encode())
        enregistrer(self.chemin, json.dumps({"chiffre": chiffre.decode()}))

    def preparer(self) -> None:
        """Crée la clé à la première connexion, ou après sa perte. Échoue si l'accès ne pourra pas être chiffré."""
        if not self.cle.exists():
            enregistrer(self.cle, Fernet.generate_key().decode())
        self._cles()

    def changer_cle(self) -> None:
        """Chiffre l'accès avec une clé neuve. Peut être interrompu à tout moment, puis recommencé."""
        if self.chemin.exists():
            self.lire()  # ne rien changer si l'accès ne s'ouvre pas
        self.preparer()
        nouvelle = Fernet.generate_key().decode()
        enregistrer(self.cle, f"{nouvelle}\n{self.cle.read_text(encoding='utf-8')}")
        if self.chemin.exists():
            self.ecrire(self.lire())
        enregistrer(self.cle, nouvelle)

    def _cles(self) -> MultiFernet:
        """Une clé par ligne. La première chiffre ; les suivantes ne restent que le temps d'un changement de clé."""
        if not self.cle.exists():
            raise CoffreError(
                f"Clé {self.cle} introuvable : remettez-la en place, ou refaites la connexion (python -m retro.connexion)."
            )
        try:
            return MultiFernet([Fernet(ligne) for ligne in lire_prive(self.cle).split()])
        except (OSError, ValueError) as exc:
            raise CoffreError(
                f"La clé {self.cle} est illisible ou abîmée : remettez-la en place, ou supprimez-la et refaites la connexion "
                "(python -m retro.connexion)."
            ) from exc
