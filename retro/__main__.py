"""Lance Rétro en une seule commande, sur cet ordinateur : la collecte, l'API et le site.

    uv run python -m retro

Le site s'ouvre sur http://localhost:8000. Ctrl+C arrête tout.
"""

import logging
import sys

from retro.api import servir
from retro.collecteur import preparer_journal, tourner
from retro.reglages import Reglages

journal = logging.getLogger("retro")


def main() -> int:
    preparer_journal()
    try:
        reglages = Reglages.depuis_environnement()
    except ValueError as exc:
        journal.error("%s", exc)
        return 1
    return servir(reglages, lambda arret: tourner(reglages, arret))


if __name__ == "__main__":
    sys.exit(main())
