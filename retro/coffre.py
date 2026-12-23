"""Fichier des accès My Renault, lisible par son seul propriétaire.

Il contient le jeton de session Renault, jamais le mot de passe. Comme pour
les clés SSH, un fichier lisible par d'autres utilisateurs est refusé.
"""

import json
import os
import stat
from pathlib import Path


class CoffreError(Exception):
    pass


def ecrire(chemin: Path, contenu: dict) -> None:
    chemin.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    provisoire = chemin.with_suffix(".tmp")
    # Fichier créé directement avec les droits 600 : jamais lisible par d'autres
    fd = os.open(provisoire, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(contenu, f)
    os.chmod(provisoire, 0o600)
    os.replace(provisoire, chemin)


def lire(chemin: Path) -> dict:
    if not chemin.exists():
        raise CoffreError(
            f"{chemin} introuvable : lancez d'abord la connexion (python -m retro.connexion)."
        )
    if chemin.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise CoffreError(
            f"{chemin} est lisible par d'autres utilisateurs. Corrigez avec « chmod 600 {chemin} »."
        )
    try:
        with chemin.open(encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as exc:
        raise CoffreError(
            f"{chemin} est illisible ({type(exc).__name__}) : refaites la connexion (python -m retro.connexion)."
        ) from exc
