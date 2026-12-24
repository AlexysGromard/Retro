"""Coupe tout si des données ou des accès ont pu être volés (docs/incident.md).

    uv run python -m retro.urgence

Arrête les relevés de tous les comptes, demande à Renault de fermer leurs sessions et déconnecte tout le monde du site.
L'historique, les passkeys et les codes sont gardés : chacun peut revenir ensuite.
"""

import logging
import sqlite3
import sys

from retro.comptes import Comptes, demander_fermeture
from retro.reglages import Reglages


def couper(comptes: Comptes) -> int:
    """Renvoie le nombre d'accès que le collecteur doit faire annuler par Renault."""
    with comptes.modifier() as cnx:
        for (utilisateur,) in cnx.execute("SELECT id FROM utilisateurs").fetchall():
            demander_fermeture(cnx, utilisateur)
        cnx.execute("DELETE FROM connexions_renault")
        cnx.execute("DELETE FROM sessions")
        (attente,) = cnx.execute("SELECT COUNT(*) FROM fermetures").fetchone()
    comptes.vider_journal()
    return attente


def main() -> int:
    logging.basicConfig(level=logging.WARNING)
    reglages = Reglages.depuis_environnement()
    if not reglages.base.exists():  # ne pas créer de base pour une faute de frappe
        print(f"Aucune base dans {reglages.base}.")
        return 1
    print("Tous les comptes Rétro seront déconnectés, et leurs relevés s'arrêteront.")
    print("Rétro demandera à Renault de fermer leurs sessions, y compris dans l'application de leur téléphone.")
    if input("Tapez « couper » pour continuer : ").strip().lower() != "couper":
        print("Rien n'a été coupé.")
        return 1
    try:
        attente = couper(Comptes(reglages.base, reglages.origine))
    except (sqlite3.Error, OSError) as exc:
        print(f"Rien n'a été coupé ({exc}). Arrêtez Rétro, puis relancez cette commande.")
        return 1
    print(f"C'est coupé. {attente} accès à faire annuler par Renault : le collecteur doit tourner pour le faire.")
    print("Ses messages disent « Sessions My Renault fermées » pour chacun. Suite : docs/incident.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
