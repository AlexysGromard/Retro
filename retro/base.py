"""Base de données des relevés (SQLite)."""

import sqlite3
from contextlib import closing
from dataclasses import astuple, dataclass
from pathlib import Path

# Plus grand entier que SQLite sait stocker
ID_MAXIMUM = 2**63 - 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS vehicules (
    id INTEGER PRIMARY KEY,
    vin TEXT NOT NULL UNIQUE,
    modele TEXT,
    code_modele TEXT,
    energie TEXT,
    ajoute_le TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS releves (
    id INTEGER PRIMARY KEY,
    vehicule_id INTEGER NOT NULL REFERENCES vehicules (id),
    horodatage TEXT NOT NULL,   -- première lecture de cet état
    verifie_le TEXT NOT NULL,   -- dernière lecture identique (EF-03)
    kilometrage REAL,
    latitude REAL,
    longitude REAL,
    position_le TEXT,           -- date du relevé GPS fournie par le véhicule
    autonomie REAL,
    carburant REAL
);
CREATE INDEX IF NOT EXISTS releves_par_vehicule ON releves (vehicule_id, horodatage);
"""


@dataclass(frozen=True)
class Etat:
    """Ce que le véhicule renvoie à un instant donné ; None si indisponible."""

    kilometrage: float | None = None
    latitude: float | None = None
    longitude: float | None = None
    position_le: str | None = None
    autonomie: float | None = None
    carburant: float | None = None


def creer(chemin: Path, schema: str) -> None:
    """Crée la base et les tables qui manquent. Le collecteur et l'API ont chacun leurs tables."""
    # Les positions sont sensibles : base réservée à son propriétaire.
    # SQLite donne les mêmes droits à ses fichiers -wal et -shm.
    chemin.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    chemin.touch(mode=0o600)
    chemin.chmod(0o600)
    with closing(sqlite3.connect(chemin)) as cnx:
        cnx.execute("PRAGMA journal_mode = WAL")
        cnx.executescript(schema)


class Base:
    def __init__(self, chemin: Path) -> None:
        creer(chemin, SCHEMA)
        self.cnx = sqlite3.connect(chemin)
        self.cnx.execute("PRAGMA foreign_keys = ON")

    def fermer(self) -> None:
        self.cnx.close()

    def vehicule(self, vin: str, modele: str | None, code: str | None, energie: str | None, maintenant: str) -> int:
        with self.cnx:
            self.cnx.execute(
                "INSERT INTO vehicules (vin, modele, code_modele, energie, ajoute_le) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT (vin) DO UPDATE SET modele = excluded.modele, "
                "code_modele = excluded.code_modele, energie = excluded.energie",
                (vin, modele, code, energie, maintenant),
            )
        return self.cnx.execute("SELECT id FROM vehicules WHERE vin = ?", (vin,)).fetchone()[0]

    def enregistrer(self, vehicule_id: int, etat: Etat, maintenant: str) -> bool:
        """Enregistre l'état ; renvoie False s'il est identique au précédent."""
        dernier = self.cnx.execute(
            "SELECT id, kilometrage, latitude, longitude, position_le, autonomie, carburant "
            "FROM releves WHERE vehicule_id = ? ORDER BY id DESC LIMIT 1",
            (vehicule_id,),
        ).fetchone()
        with self.cnx:
            if dernier and tuple(dernier[1:]) == astuple(etat):
                self.cnx.execute("UPDATE releves SET verifie_le = ? WHERE id = ?", (maintenant, dernier[0]))
                return False
            self.cnx.execute(
                "INSERT INTO releves (vehicule_id, horodatage, verifie_le, kilometrage, latitude, "
                "longitude, position_le, autonomie, carburant) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (vehicule_id, maintenant, maintenant, *astuple(etat)),
            )
            return True
