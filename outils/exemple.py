"""Crée une base d'exemple, pour essayer le site sans voiture ni compte My Renault.

    uv run python -m outils.exemple

Tout est inventé et rien n'est envoyé à Renault. La base est écrite dans
donnees/exemple.sqlite, jamais dans celle du collecteur.
"""

import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

from retro.base import Base, Etat

CHEMIN = Path("donnees/exemple.sqlite")
LYON = [(45.7485, 4.8467), (45.7835, 4.8722), (45.7317, 4.8857)]


def remplir(base: Base, maintenant: datetime) -> None:
    def date(**ecart: float) -> str:
        return (maintenant - timedelta(**ecart)).isoformat(timespec="seconds")

    # Une citadine suivie depuis un an, relevée matin et soir
    alea = random.Random(11)
    clio = base.vehicule("EXEMPLE0000000001", "Clio", None, None, date(days=366))
    kilometrage = 4000
    for jour in range(366, 0, -1):
        for heures in (0, 10):
            if alea.random() < 0.6:
                kilometrage += alea.randint(3, 25)
            latitude, longitude = alea.choice(LYON)
            quand = date(days=jour, hours=-heures)
            base.enregistrer(clio, Etat(kilometrage, latitude, longitude, quand, 400, 30), quand)
    base.enregistrer(clio, Etat(kilometrage + 9, *LYON[0], date(minutes=40), 412, 28), date(minutes=4))

    # Une électrique suivie depuis deux jours, sans position ni carburant
    zoe = base.vehicule("EXEMPLE0000000002", "Zoé", None, None, date(days=2))
    for jours, compteur in ((2, 21500), (1.5, 21512), (1, 21512), (0, 21547)):
        base.enregistrer(zoe, Etat(kilometrage=compteur), date(days=jours))

    # Une voiture sans services connectés
    base.vehicule("EXEMPLE0000000003", "Twingo", None, None, date(days=2))


def main() -> None:
    CHEMIN.unlink(missing_ok=True)
    base = Base(CHEMIN)
    remplir(base, datetime.now(UTC))
    base.fermer()
    print(f"Base d'exemple créée. Pour l'utiliser : RETRO_BASE={CHEMIN} uv run python -m retro.api")


if __name__ == "__main__":
    main()
