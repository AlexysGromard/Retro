"""Change la clé qui chiffre l'accès My Renault, sans refaire la connexion.

    uv run python -m retro.cle

Si l'accès et la clé ont pu être copiés ensemble, cela ne suffit pas : suivre « Si un accès est volé » dans le README.
"""

import logging
import sys

from retro.coffre import CoffreError
from retro.reglages import Reglages


def main() -> int:
    logging.basicConfig(level=logging.WARNING)
    coffre = Reglages.depuis_environnement().coffre
    try:
        coffre.changer_cle()
    except (CoffreError, OSError) as exc:
        print(f"La clé n'a pas été changée. {exc}")
        return 1
    print(f"Clé changée, dans {coffre.cles}. L'ancienne est supprimée et n'ouvre plus l'accès enregistré ici.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
