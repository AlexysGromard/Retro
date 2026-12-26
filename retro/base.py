"""Base de données de Rétro (SQLite) : comptes, voitures et relevés."""

import logging
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from retro import positions

journal = logging.getLogger("retro.base")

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
    codes_gardes INTEGER NOT NULL DEFAULT 0,   -- l'utilisateur a dit avoir mis ses codes en lieu sûr
    cle_positions BLOB,                        -- clé publique créée par son navigateur, jamais remplacée (retro/positions.py)
    mois_positions INTEGER NOT NULL DEFAULT 12,  -- durée de conservation des positions et des trajets (ENF-34)
    code_utilise_le TEXT,                      -- dernière fois qu'un code a servi, même s'il a été remplacé depuis
    -- passkey créée avec un code, tant que l'utilisateur n'a pas dit lesquelles il a encore
    passkey_du_code INTEGER REFERENCES passkeys (id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS passkeys (
    id INTEGER PRIMARY KEY,
    utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs (id) ON DELETE CASCADE,
    identifiant_cle BLOB NOT NULL UNIQUE,
    cle_publique BLOB NOT NULL,
    compteur INTEGER NOT NULL,
    creee_le TEXT NOT NULL,
    nom TEXT NOT NULL DEFAULT 'Passkey',
    utilisee_le TEXT,                          -- dernière connexion
    enveloppe BLOB                             -- clé privée des positions, que seule cette passkey ouvre (une à quatre)
);
CREATE TABLE IF NOT EXISTS codes_recuperation (
    empreinte BLOB PRIMARY KEY,
    utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs (id) ON DELETE CASCADE,
    utilise_le TEXT,
    enveloppe BLOB                             -- clé privée des positions, que seul ce code ouvre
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
    suivi INTEGER,                        -- 1 si son propriétaire l'a choisie, vide s'il n'a encore rien choisi
    transmet INTEGER,                     -- 0 si elle ne fournit aucune donnée (EF-42), vide si on ne sait pas encore
    presente INTEGER NOT NULL DEFAULT 1,  -- 0 si elle n'est plus dans le compte My Renault
    carburant TEXT,                       -- ce que son propriétaire met dedans : Renault ne donne que l'énergie (retro/prix.py)
    UNIQUE (utilisateur_id, vin)
);
CREATE TABLE IF NOT EXISTS connexions_renault (
    id INTEGER PRIMARY KEY AUTOINCREMENT,  -- se reconnecter crée une ligne neuve, avec un numéro jamais utilisé
    utilisateur_id INTEGER NOT NULL UNIQUE REFERENCES utilisateurs (id) ON DELETE CASCADE,
    statut TEXT NOT NULL DEFAULT 'active',  -- ou 'a_reconnecter', ou 'a_valider' si Renault attend quelque chose de l'utilisateur
    cle TEXT NOT NULL,                      -- nom de la clé qui ouvre l'accès (retro/coffre.py)
    acces BLOB,                             -- chiffré, vide quand Renault a fermé la session
    connectee_le TEXT NOT NULL,
    listee_le TEXT                          -- vide tant que les voitures du compte n'ont pas été cherchées
);
-- Accès retirés du site, que le collecteur doit encore faire annuler par Renault (24 heures au plus)
CREATE TABLE IF NOT EXISTS fermetures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    compte TEXT NOT NULL,          -- identifiant, nécessaire pour ouvrir l'accès : le compte est peut-être supprimé
    cle TEXT NOT NULL,
    acces BLOB NOT NULL,
    demandee_le INTEGER NOT NULL   -- en secondes
);
CREATE TABLE IF NOT EXISTS cle_publique (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    valeur BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS releves (
    id INTEGER PRIMARY KEY,
    vehicule_id INTEGER NOT NULL REFERENCES vehicules (id),
    horodatage TEXT NOT NULL,   -- première lecture de cet état
    verifie_le TEXT NOT NULL,   -- dernière lecture identique (EF-03)
    kilometrage REAL,
    position BLOB,              -- chiffrée pour le propriétaire de la voiture, le serveur ne sait pas la relire
    position_le TEXT,           -- date du relevé GPS fournie par le véhicule
    autonomie REAL,
    carburant REAL
);
-- Positions d'une version précédente. Elles sont chiffrées puis effacées d'ici dès que leur propriétaire a une clé.
CREATE TABLE IF NOT EXISTS positions_en_clair (
    releve_id INTEGER PRIMARY KEY REFERENCES releves (id) ON DELETE CASCADE,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL
);
-- Image donnée par My Renault (retro/image.py). À part, pour ne pas la relire avec chaque liste de voitures.
CREATE TABLE IF NOT EXISTS images (
    vehicule_id INTEGER PRIMARY KEY REFERENCES vehicules (id) ON DELETE CASCADE,
    adresse TEXT NOT NULL,      -- chez Renault : si elle change, l'image aussi
    contenu BLOB NOT NULL       -- PNG
);
-- Ce que l'utilisateur a corrigé d'un plein. Le navigateur chiffre avant d'envoyer : la station dirait où était la voiture.
CREATE TABLE IF NOT EXISTS pleins (
    vehicule_id INTEGER NOT NULL REFERENCES vehicules (id) ON DELETE CASCADE,
    vu_le TEXT NOT NULL,        -- horodatage du relevé qui a montré la hausse
    correction BLOB NOT NULL,
    PRIMARY KEY (vehicule_id, vu_le)
);
-- Appels de phares et klaxons demandés sur le site, envoyés par le collecteur (retro/commandes.py)
CREATE TABLE IF NOT EXISTS commandes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicule_id INTEGER NOT NULL REFERENCES vehicules (id) ON DELETE CASCADE,
    commande TEXT NOT NULL,                      -- 'phares' ou 'klaxon'
    demandee_le INTEGER NOT NULL,                -- en secondes
    resultat TEXT NOT NULL DEFAULT 'demandee'    -- puis 'en_cours' juste avant l'envoi, puis ce qu'il a donné
);
CREATE INDEX IF NOT EXISTS releves_par_vehicule ON releves (vehicule_id, horodatage);
CREATE INDEX IF NOT EXISTS commandes_par_vehicule ON commandes (vehicule_id, demandee_le);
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
    # Choix des voitures : celles déjà relevées le restent
    ("vehicules", "suivi"): """
ALTER TABLE vehicules ADD COLUMN suivi INTEGER;
ALTER TABLE vehicules ADD COLUMN transmet INTEGER;
ALTER TABLE vehicules ADD COLUMN presente INTEGER NOT NULL DEFAULT 1;
UPDATE vehicules SET suivi = 1, transmet = EXISTS (SELECT 1 FROM releves WHERE vehicule_id = vehicules.id);
""",
    # Positions chiffrées. Une table qui manquait vient d'être créée avec sa colonne, d'où trois mises à jour séparées.
    ("utilisateurs", "cle_positions"): "ALTER TABLE utilisateurs ADD COLUMN cle_positions BLOB",
    ("passkeys", "enveloppe"): "ALTER TABLE passkeys ADD COLUMN enveloppe BLOB",
    ("codes_recuperation", "enveloppe"): "ALTER TABLE codes_recuperation ADD COLUMN enveloppe BLOB",
    ("releves", "position"): """
ALTER TABLE releves ADD COLUMN position BLOB;
INSERT INTO positions_en_clair SELECT id, latitude, longitude FROM releves WHERE latitude IS NOT NULL AND longitude IS NOT NULL;
ALTER TABLE releves DROP COLUMN latitude;
ALTER TABLE releves DROP COLUMN longitude;
""",
    ("vehicules", "carburant"): "ALTER TABLE vehicules ADD COLUMN carburant TEXT",
    ("utilisateurs", "mois_positions"): "ALTER TABLE utilisateurs ADD COLUMN mois_positions INTEGER NOT NULL DEFAULT 12",
    # Suites d'une récupération. Un code déjà utilisé n'est pas repris : il a pu être seulement remplacé.
    ("utilisateurs", "code_utilise_le"): "ALTER TABLE utilisateurs ADD COLUMN code_utilise_le TEXT",
    ("utilisateurs", "passkey_du_code"): """
ALTER TABLE utilisateurs ADD COLUMN passkey_du_code INTEGER REFERENCES passkeys (id) ON DELETE SET NULL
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
        cnx.execute("PRAGMA secure_delete = ON")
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


def preparer_connexion(cnx: sqlite3.Connection) -> None:
    cnx.execute("PRAGMA foreign_keys = ON")
    # Une ligne supprimée est remplacée par des zéros. Sinon, une position resterait lisible dans le fichier.
    cnx.execute("PRAGMA secure_delete = ON")


def oui_non(valeur: int | None) -> bool | None:
    return None if valeur is None else bool(valeur)


class Base:
    """Relevés, vus par le collecteur."""

    def __init__(self, chemin: Path) -> None:
        creer(chemin)
        self.cnx = sqlite3.connect(chemin)
        preparer_connexion(self.cnx)
        # Dernière position vue pour chaque voiture, jamais écrite : elle sert à reconnaître un relevé identique
        self.vues: dict[int, tuple[float, float] | None] = {}

    def fermer(self) -> None:
        self.cnx.close()

    def utilisateurs(self) -> dict[str, int]:
        """Numéro de chaque compte Rétro, d'après l'identifiant que son propriétaire voit sur le site."""
        return dict(self.cnx.execute("SELECT identifiant, id FROM utilisateurs"))

    def connexions(self) -> list[tuple[int, int, str, str, bytes]]:
        """Accès My Renault utilisables : numéro, compte Rétro, son identifiant, nom de la clé et accès chiffré."""
        return self.cnx.execute(
            "SELECT connexions_renault.id, utilisateur_id, identifiant, cle, acces FROM connexions_renault "
            "JOIN utilisateurs ON utilisateurs.id = utilisateur_id WHERE acces IS NOT NULL ORDER BY connexions_renault.id"
        ).fetchall()

    def connexions_depuis(self, date: int) -> set[int]:
        """Numéros des accès enregistrés depuis cette date, en secondes."""
        return {numero for numero, in self.cnx.execute("SELECT id FROM connexions_renault WHERE unixepoch(connectee_le) >= ?", (date,))}

    def existe(self, connexion: int) -> bool:
        """Faux si l'utilisateur s'est déconnecté, reconnecté ou a supprimé son compte entre-temps."""
        return bool(self.cnx.execute("SELECT 1 FROM connexions_renault WHERE id = ?", (connexion,)).fetchone())

    def a_relever(self, connexion: int, vin: str) -> bool:
        """À vérifier avant de lire la voiture chez Renault, puis avant d'enregistrer la réponse."""
        return bool(
            self.cnx.execute(
                "SELECT 1 FROM vehicules JOIN connexions_renault USING (utilisateur_id) "
                "WHERE connexions_renault.id = ? AND vin = ? AND suivi",
                (connexion, vin),
            ).fetchone()
        )

    def oublier_les_vues(self) -> None:
        """Efface de la mémoire la dernière position des voitures qui ne sont plus relevées."""
        suivies = {
            numero for numero, in self.cnx.execute(
                "SELECT vehicules.id FROM vehicules JOIN connexions_renault USING (utilisateur_id) WHERE suivi AND acces IS NOT NULL"
            )
        }
        for numero in self.vues.keys() - suivies:
            del self.vues[numero]

    def suiveurs(self, vin: str) -> int:
        """Nombre de comptes qui relèvent cette voiture. Un compte en panne ou qui n'y a plus accès ne compte pas."""
        return self.cnx.execute(
            "SELECT COUNT(*) FROM vehicules JOIN connexions_renault USING (utilisateur_id) "
            "WHERE vin = ? AND suivi AND presente AND transmet IS NOT 0 AND acces IS NOT NULL AND statut = 'active'",
            (vin,),
        ).fetchone()[0]

    def fermetures(self) -> list[int]:
        """Numéros des accès à faire annuler par Renault."""
        return [numero for numero, in self.cnx.execute("SELECT id FROM fermetures ORDER BY id")]

    def fermeture(self, numero: int) -> tuple[str, str, bytes, int]:
        """Identifiant du compte, nom de la clé, accès chiffré et date de la demande, en secondes."""
        return self.cnx.execute("SELECT compte, cle, acces, demandee_le FROM fermetures WHERE id = ?", (numero,)).fetchone()

    def oublier_fermeture(self, numero: int) -> None:
        with self.cnx:
            self.cnx.execute("DELETE FROM fermetures WHERE id = ?", (numero,))
        # Le fichier garde sinon une copie de l'accès jusqu'à ce que SQLite y recopie son journal
        occupe, *_ = self.cnx.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        if occupe:
            journal.warning("Le journal de la base n'a pas pu être vidé : il le sera au prochain arrêt de Rétro.")

    def noter_connexion(self, connexion: int, statut: str, *, fermee: bool = False) -> None:
        """Sans effet si l'utilisateur s'est reconnecté entre-temps. Un accès fermé par Renault ne sert plus : il est effacé."""
        with self.cnx:
            self.cnx.execute(
                "UPDATE connexions_renault SET statut = ?, acces = CASE WHEN ? THEN NULL ELSE acces END WHERE id = ?",
                (statut, fermee, connexion),
            )

    def noter_liste(self, connexion: int, maintenant: str) -> None:
        with self.cnx:
            self.cnx.execute("UPDATE connexions_renault SET listee_le = ? WHERE id = ?", (maintenant, connexion))

    def vehicule(
        self,
        utilisateur: int | None,
        vin: str,
        modele: str | None,
        code: str | None,
        energie: str | None,
        maintenant: str,
        suivi: bool | None = True,
    ) -> int:
        """Numéro de cette voiture pour ce compte, où elle est ajoutée si elle est nouvelle. `suivi` ne change pas ensuite."""
        with self.cnx:
            lignes = self.cnx.execute(
                "INSERT INTO vehicules (utilisateur_id, vin, modele, code_modele, energie, ajoute_le, suivi) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (utilisateur_id, vin) DO UPDATE SET modele = excluded.modele, "
                "code_modele = excluded.code_modele, energie = excluded.energie RETURNING id",
                (utilisateur, vin, modele, code, energie, maintenant, suivi),
            ).fetchall()
        return lignes[0][0]

    def vehicules(self, utilisateur: int) -> dict[str, tuple[int, bool | None, bool | None]]:
        """Voitures du compte, par VIN : numéro, choisie ou non, et si elle transmet des données. None si on ne sait pas."""
        lignes = self.cnx.execute("SELECT vin, id, suivi, transmet FROM vehicules WHERE utilisateur_id = ?", (utilisateur,))
        return {vin: (numero, oui_non(suivi), oui_non(transmet)) for vin, numero, suivi, transmet in lignes}

    def noter_presence(self, utilisateur: int, vins: set[str], *, complete: bool = True) -> None:
        """Voitures que le compte My Renault contient aujourd'hui. Les autres gardent leur historique et leur choix.

        `complete` est faux si une partie du compte n'a pas pu être lue : une voiture non listée n'est alors pas partie.
        """
        with self.cnx:
            self.cnx.executemany(
                "UPDATE vehicules SET presente = ? WHERE id = ?",
                [(vin in vins, numero) for vin, (numero, _, _) in self.vehicules(utilisateur).items() if complete or vin in vins],
            )

    def noter_transmet(self, vehicule_id: int, transmet: bool) -> None:
        with self.cnx:
            self.cnx.execute("UPDATE vehicules SET transmet = ? WHERE id = ?", (transmet, vehicule_id))

    def adresse_image(self, vehicule_id: int) -> str | None:
        """D'où vient l'image enregistrée pour cette voiture."""
        ligne = self.cnx.execute("SELECT adresse FROM images WHERE vehicule_id = ?", (vehicule_id,)).fetchone()
        return ligne and ligne[0]

    def enregistrer_image(self, vehicule_id: int, adresse: str, contenu: bytes) -> None:
        with self.cnx:
            self.cnx.execute("INSERT OR REPLACE INTO images VALUES (?, ?, ?)", (vehicule_id, adresse, contenu))

    def cle_positions(self, utilisateur: int) -> bytes | None:
        """Clé publique du compte, vide tant que son propriétaire ne l'a pas créée sur le site."""
        ligne = self.cnx.execute("SELECT cle_positions FROM utilisateurs WHERE id = ?", (utilisateur,)).fetchone()
        return ligne and ligne[0]

    def enregistrer(self, vehicule_id: int, etat: Etat, maintenant: str) -> bool:
        """Enregistre l'état ; renvoie False s'il est identique au précédent.

        La position est chiffrée pour le propriétaire de la voiture. S'il n'a pas encore de clé, elle n'est pas enregistrée.
        """
        proprietaire = self.cnx.execute("SELECT utilisateur_id FROM vehicules WHERE id = ?", (vehicule_id,)).fetchone()
        cle = proprietaire and self.cle_positions(proprietaire[0])
        lieu = None
        if cle and etat.latitude is not None and etat.longitude is not None:
            lieu = etat.latitude, etat.longitude
        position_le = etat.position_le if lieu else None
        valeurs = etat.kilometrage, position_le, etat.autonomie, etat.carburant
        dernier = self.cnx.execute(
            "SELECT id, position IS NOT NULL, kilometrage, position_le, autonomie, carburant "
            "FROM releves WHERE vehicule_id = ? ORDER BY id DESC LIMIT 1",
            (vehicule_id,),
        ).fetchone()
        # Après un redémarrage, la dernière position n'est plus connue : la même date GPS suffit à la reconnaître
        meme_lieu = lieu == self.vues[vehicule_id] if vehicule_id in self.vues else lieu is None or position_le is not None
        nouveau = not (dernier and dernier[1:] == (lieu is not None, *valeurs) and meme_lieu)
        with self.cnx:
            if nouveau:
                self.cnx.execute(
                    "INSERT INTO releves (vehicule_id, horodatage, verifie_le, position, kilometrage, position_le, autonomie, carburant) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (vehicule_id, maintenant, maintenant, lieu and positions.chiffrer(cle, vehicule_id, *lieu), *valeurs),
                )
            else:
                self.cnx.execute("UPDATE releves SET verifie_le = ? WHERE id = ?", (maintenant, dernier[0]))
        self.vues[vehicule_id] = lieu  # une fois l'enregistrement réussi
        return nouveau
