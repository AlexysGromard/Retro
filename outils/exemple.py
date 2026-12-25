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


def remplir(base: Base, utilisateur: int | None, maintenant: datetime) -> None:
    """Ajoute les voitures au compte, ou les laisse au premier qui sera créé."""

    def date(**ecart: float) -> str:
        return (maintenant - timedelta(**ecart)).isoformat(timespec="seconds")

    cle = utilisateur is not None and base.cle_positions(utilisateur)
    sans_cle: list[tuple[int, Etat]] = []

    def noter(voiture: int, etat: Etat, quand: str) -> None:
        if base.enregistrer(voiture, etat, quand) and etat.latitude is not None and not cle:
            sans_cle.append((base.cnx.execute("SELECT MAX(id) FROM releves").fetchone()[0], etat))

    # Une citadine suivie depuis un an, qui roule matin et soir
    clio = base.vehicule(utilisateur, "EXEMPLE0000000001", "Clio", None, None, date(days=366))
    essence = 30.0
    garee = Etat(4000, *LYON[0], date(days=366), 540, 30)
    noter(clio, garee, date(days=366))

    def rouler(km: int, lieu: tuple[float, float], arrivee: float, absence: float = 20) -> None:
        """Trajet terminé il y a `arrivee` minutes, après `absence` minutes sans nouveau relevé."""
        nonlocal garee, essence
        noter(clio, garee, date(minutes=arrivee + absence))  # encore garée avant le départ
        essence -= km * 0.055
        if essence < 8:  # plein fait en route
            essence += 30
        garee = Etat(garee.kilometrage + km, *lieu, date(minutes=arrivee), round(essence * 18), round(essence))
        noter(clio, garee, date(minutes=arrivee - 3))

    alea = random.Random(11)
    for jour in range(365, 1, -1):
        for heures in (0, 10):
            if 9 <= jour <= 12:  # collecteur arrêté : la voiture roule sans être relevée
                garee = Etat(garee.kilometrage + 7, *LYON[0], date(days=jour), garee.autonomie, garee.carburant)
            elif alea.random() < 0.6:
                ailleurs = [lieu for lieu in LYON if lieu != (garee.latitude, garee.longitude)]
                rouler(alea.randint(3, 25), alea.choice(ailleurs), (jour * 24 - heures) * 60)
    # Les derniers trajets montrent chaque cas : normal, collecte coupée, heure de départ déduite, aller-retour
    rouler(8, LYON[2], 32 * 60)
    rouler(31, LYON[0], 26 * 60, absence=5 * 60)
    rouler(42, LYON[1], 9 * 60, absence=5)
    rouler(6, LYON[1], 6 * 60)
    rouler(9, LYON[0], 43)
    noter(clio, garee, date(minutes=4))

    # Une électrique suivie depuis deux jours, sans position ni carburant
    zoe = base.vehicule(utilisateur, "EXEMPLE0000000002", "Zoé", None, None, date(days=2))
    for jours, compteur in ((2, 21500), (1.5, 21512), (1, 21512), (0, 21547)):
        noter(zoe, Etat(kilometrage=compteur), date(days=jours))

    # Une voiture sans services connectés
    base.noter_transmet(base.vehicule(utilisateur, "EXEMPLE0000000003", "Twingo", None, None, date(days=2)), False)

    # Sans clé, ces positions inventées sont gardées comme le faisait une ancienne version : le compte les chiffrera
    with base.cnx:
        base.cnx.executemany(
            "INSERT INTO positions_en_clair VALUES (?, ?, ?)", [(releve, e.latitude, e.longitude) for releve, e in sans_cle]
        )
        base.cnx.executemany("UPDATE releves SET position_le = ? WHERE id = ?", [(e.position_le, releve) for releve, e in sans_cle])


def main() -> None:
    base = Base(CHEMIN)
    # Le compte créé sur le site est gardé, avec sa passkey
    with base.cnx:
        base.cnx.execute("DELETE FROM releves")
        base.cnx.execute("DELETE FROM vehicules")
    remplir(base, min(base.utilisateurs().values(), default=None), datetime.now(UTC))
    base.fermer()
    print(f"Base d'exemple créée. Pour l'utiliser : RETRO_BASE={CHEMIN} uv run python -m retro.api")


if __name__ == "__main__":
    main()
