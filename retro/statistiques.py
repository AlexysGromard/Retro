"""Affiche combien de comptes et de voitures utilisent Rétro, sans rien dire de qui que ce soit.

    uv run python -m retro.statistiques

Seulement des totaux, lus dans la base sans rien y changer. Rien n'est envoyé à Renault ni ailleurs.
"""

import sqlite3
import sys
import time
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from retro.reglages import Reglages

JOUR = 24 * 3600


def compter(chemin: Path) -> dict[str, int]:
    """Totaux à afficher, dans l'ordre."""
    # En lecture seule : une faute de frappe ne crée pas de base, et celle d'une autre version n'est pas modifiée
    with closing(sqlite3.connect(f"{chemin.resolve().as_uri()}?mode=ro", uri=True, timeout=10)) as cnx:
        cnx.execute("BEGIN")  # les mêmes données pour tous les totaux

        def total(requete: str, *valeurs: object) -> int:
            return cnx.execute(requete, valeurs).fetchone()[0]

        def actifs(jours: int) -> int:
            """Une session fermée ne laisse que la date de sa connexion : quelques visites échappent donc au compte."""
            limite = int(time.time()) - jours * JOUR
            jour = datetime.fromtimestamp(limite, UTC).isoformat()
            return total(
                "SELECT COUNT(*) FROM utilisateurs AS u WHERE cree_le > ?1 "
                "OR EXISTS (SELECT 1 FROM passkeys WHERE utilisateur_id = u.id AND (utilisee_le > ?1 OR creee_le > ?1)) "
                "OR EXISTS (SELECT 1 FROM sessions WHERE utilisateur_id = u.id AND utilisee_le > ?2)",
                jour, limite,
            )

        def acces(statut: str) -> int:
            return total("SELECT COUNT(*) FROM connexions_renault WHERE statut = ?", statut)

        return {
            "Comptes créés": total("SELECT COUNT(*) FROM utilisateurs"),
            "  utilisés depuis 7 jours": actifs(7),
            "  utilisés depuis 30 jours": actifs(30),
            # Deux comptes peuvent suivre la même
            "Voitures suivies": total("SELECT COUNT(DISTINCT vin) FROM vehicules WHERE suivi AND utilisateur_id IS NOT NULL"),
            "Accès My Renault actifs": acces("active"),
            "  à valider auprès de Renault": acces("a_valider"),
            "  à reconnecter": acces("a_reconnecter"),
        }


def main() -> int:
    chemin = Reglages.depuis_environnement().base
    if not chemin.exists():
        raise SystemExit(f"Aucune base dans {chemin} : lancez d'abord Rétro.")
    try:
        totaux = compter(chemin)
    except sqlite3.Error as exc:
        raise SystemExit(f"Base illisible ({exc}). Si Rétro vient d'être mis à jour, relancez-le d'abord.") from None
    for nom, nombre in totaux.items():
        print(f"{nom:<32}{nombre:>6}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
