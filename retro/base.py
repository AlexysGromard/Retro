"""Base de données de Rétro (SQLite) : comptes, voitures et relevés."""

import sqlite3
import time
from contextlib import closing
from dataclasses import astuple, dataclass
from pathlib import Path

# Plus grand entier que SQLite sait stocker
ID_MAXIMUM = 2**63 - 1
# Secondes laissées à un autre programme qui prépare la base
ATTENTE_MAXIMALE = 10

SCHEMA = """
CREATE TABLE IF NOT EXISTS utilisateurs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,      -- jamais réutilisé après une suppression
    identifiant TEXT NOT NULL UNIQUE,          -- nom affiché par l'appareil à côté de la passkey
    identifiant_passkey BLOB NOT NULL UNIQUE,  -- « user handle » WebAuthn, tiré au hasard
    cree_le TEXT NOT NULL,
    codes_gardes INTEGER NOT NULL DEFAULT 0    -- l'utilisateur a dit avoir mis ses codes en lieu sûr
);
CREATE TABLE IF NOT EXISTS passkeys (
    id INTEGER PRIMARY KEY,
    utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs (id) ON DELETE CASCADE,
    identifiant_cle BLOB NOT NULL UNIQUE,
    cle_publique BLOB NOT NULL,
    compteur INTEGER NOT NULL,
    creee_le TEXT NOT NULL,
    nom TEXT NOT NULL DEFAULT 'Passkey',
    utilisee_le TEXT                           -- dernière connexion
);
CREATE TABLE IF NOT EXISTS codes_recuperation (
    empreinte BLOB PRIMARY KEY,
    utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs (id) ON DELETE CASCADE,
    utilise_le TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
    empreinte BLOB PRIMARY KEY,
    utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs (id) ON DELETE CASCADE,
    ouverte_le INTEGER NOT NULL,               -- en secondes, comme utilisee_le
    utilisee_le INTEGER NOT NULL,
    passkey_id INTEGER REFERENCES passkeys (id) ON DELETE CASCADE
);
-- Une voiture suivie par deux comptes a deux lignes : l'acheteur ne voit jamais les trajets du vendeur
CREATE TABLE IF NOT EXISTS vehicules (
    id INTEGER PRIMARY KEY,
    utilisateur_id INTEGER REFERENCES utilisateurs (id),  -- vide avant le premier compte, à qui elle sera donnée
    vin TEXT NOT NULL,
    modele TEXT,
    code_modele TEXT,
    energie TEXT,
    ajoute_le TEXT NOT NULL,
    UNIQUE (utilisateur_id, vin)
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

# Reprise d'une base plus ancienne : si la colonne manque dans la table, ces requêtes sont exécutées
MISES_A_JOUR = {
    # Codes de récupération. Il faut se reconnecter une fois : on ne sait pas quelle passkey a ouvert les sessions.
    ("passkeys", "nom"): """
ALTER TABLE utilisateurs ADD COLUMN codes_gardes INTEGER NOT NULL DEFAULT 0;
ALTER TABLE passkeys ADD COLUMN nom TEXT NOT NULL DEFAULT 'Passkey';
ALTER TABLE passkeys ADD COLUMN utilisee_le TEXT;
ALTER TABLE sessions ADD COLUMN passkey_id INTEGER REFERENCES passkeys (id) ON DELETE CASCADE;
DELETE FROM sessions;
DROP TABLE IF EXISTS defis;
""",
    # Propriétaire des voitures. SQLite ne sait pas retirer « UNIQUE (vin) » : la table est recopiée.
    ("vehicules", "utilisateur_id"): """
CREATE TABLE vehicules_neuf (
    id INTEGER PRIMARY KEY,
    utilisateur_id INTEGER REFERENCES utilisateurs (id),
    vin TEXT NOT NULL,
    modele TEXT,
    code_modele TEXT,
    energie TEXT,
    ajoute_le TEXT NOT NULL,
    UNIQUE (utilisateur_id, vin)
);
INSERT INTO vehicules_neuf SELECT id, (SELECT MIN(id) FROM utilisateurs), vin, modele, code_modele, energie, ajoute_le FROM vehicules;
DROP TABLE vehicules;
ALTER TABLE vehicules_neuf RENAME TO vehicules;
""",
}


@dataclass(frozen=True)
class Etat:
    """Ce que le véhicule renvoie à un instant donné ; None si indisponible."""

    kilometrage: float | None = None
    latitude: float | None = None
    longitude: float | None = None
    position_le: str | None = None
    autonomie: float | None = None
    carburant: float | None = None


def creer(chemin: Path) -> None:
    """Crée la base si elle manque, ou met à jour celle d'une version précédente."""
    # Les positions sont sensibles : base réservée à son propriétaire.
    # SQLite donne les mêmes droits à ses fichiers -wal et -shm.
    chemin.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    chemin.touch(mode=0o600)
    chemin.chmod(0o600)
    # Le site et le collecteur démarrent ensemble, et SQLite n'attend pas son tour pour passer en mode WAL
    fin = time.monotonic() + ATTENTE_MAXIMALE
    while True:
        try:
            return preparer(chemin)
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode & 0xFF != sqlite3.SQLITE_BUSY or time.monotonic() > fin:
                raise
        time.sleep(0.05)


def preparer(chemin: Path) -> None:
    with closing(sqlite3.connect(chemin, isolation_level=None)) as cnx:
        cnx.execute("PRAGMA journal_mode = WAL")
        # Sinon, recopier une table supprimerait les lignes qui en dépendent
        cnx.execute("PRAGMA foreign_keys = OFF")
        with cnx:
            cnx.execute("BEGIN IMMEDIATE")
            executer(cnx, SCHEMA)
            for (table, colonne), requetes in MISES_A_JOUR.items():
                if colonne not in {ligne[1] for ligne in cnx.execute(f"PRAGMA table_info({table})")}:
                    executer(cnx, requetes)


def executer(cnx: sqlite3.Connection, requetes: str) -> None:
    """Comme executescript, qui enregistrerait la transaction en cours."""
    for requete in requetes.split(";"):
        cnx.execute(requete)


class Base:
    """Relevés, vus par le collecteur."""

    def __init__(self, chemin: Path) -> None:
        creer(chemin)
        self.cnx = sqlite3.connect(chemin)
        self.cnx.execute("PRAGMA foreign_keys = ON")

    def fermer(self) -> None:
        self.cnx.close()

    def utilisateurs(self) -> dict[str, int]:
        """Numéro de chaque compte Rétro, d'après l'identifiant que son propriétaire voit sur le site."""
        return dict(self.cnx.execute("SELECT identifiant, id FROM utilisateurs"))

    def vehicule(
        self, utilisateur: int | None, vin: str, modele: str | None, code: str | None, energie: str | None, maintenant: str
    ) -> int:
        """Numéro de cette voiture pour ce compte, où elle est ajoutée si elle est nouvelle."""
        with self.cnx:
            lignes = self.cnx.execute(
                "INSERT INTO vehicules (utilisateur_id, vin, modele, code_modele, energie, ajoute_le) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (utilisateur_id, vin) DO UPDATE SET modele = excluded.modele, "
                "code_modele = excluded.code_modele, energie = excluded.energie RETURNING id",
                (utilisateur, vin, modele, code, energie, maintenant),
            ).fetchall()
        return lignes[0][0]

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
