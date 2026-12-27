"""Change la clé qui chiffre les accès My Renault, sans refaire les connexions.

    uv run python -m retro.cle

Si la base et la clé ont pu être copiées ensemble, cela ne suffit pas : suivre « Si un accès est volé » dans docs/guide.md.
"""

import logging
import sqlite3
import sys

from retro.base import creer
from retro.coffre import CoffreError
from retro.reglages import Reglages


def main() -> int:
    logging.basicConfig(level=logging.WARNING)
    reglages = Reglages.depuis_environnement()
    if not reglages.base.exists():  # ne pas créer de base pour une faute de frappe
        print(f"Aucune base dans {reglages.base}.")
        return 1
    try:
        creer(reglages.base)
        perdus = reglages.coffre.changer_cle()
    except (CoffreError, OSError, sqlite3.Error) as exc:
        print(f"La clé n'a pas été changée. {exc}")
        return 1
    print(f"Clé changée, dans {reglages.cles}. Les accès My Renault enregistrés s'ouvrent avec la nouvelle.")
    if perdus:
        print(f"{perdus} accès n'ont pas pu être relus : leur ancienne clé, si elle existe encore, est gardée.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
