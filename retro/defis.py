"""Demandes en cours, gardées en mémoire : un seul programme sert l'API, et un redémarrage les annule."""

import secrets
import threading
import time
from dataclasses import dataclass
from typing import Literal

DUREE_DEFI = 5 * 60
# Une connexion se demande sans compte : un robot ne doit pas pouvoir remplir la mémoire
DEFIS_MAXIMUM = 10_000
# Freine un robot qui essaie des codes au hasard (ENF-08), même si leur longueur suffit à les protéger
ESSAIS_MAXIMUM = 10
DUREE_ESSAIS = 15 * 60
# Sans cette limite, un robot effacerait les demandes des autres en remplissant la mémoire
DEMANDES_MAXIMUM = 60
DEMANDES_PAR_RESEAU = 600
TROP_DE_DEMANDES = "Trop de demandes. Réessayez dans cinq minutes."
TROP_D_ESSAIS = "Trop d'essais. Réessayez dans un quart d'heure."

Usage = Literal["inscription", "connexion", "ajout", "recuperation"]


class Refus(Exception):
    """Demande refusée, avec un message à montrer à l'utilisateur."""

    def __init__(self, message: str, statut: int = 403) -> None:
        super().__init__(message)
        self.statut = statut


@dataclass(frozen=True)
class Defi:
    """Nombre au hasard que la passkey doit signer, et ce que la demande concerne."""

    usage: Usage
    valeur: bytes
    utilisateur: int | None = None  # compte déjà connu
    identifiant: str = ""  # compte à créer
    identifiant_passkey: bytes = b""
    code: bytes = b""  # empreinte du code de récupération présenté


class Defis:
    def __init__(self) -> None:
        self.verrou = threading.Lock()
        self.gardes: dict[str, tuple[float, Defi]] = {}

    def garder(self, defi: Defi) -> str:
        """Garde le défi ; le navigateur ne reçoit qu'un jeton, dans un cookie."""
        jeton, maintenant = secrets.token_urlsafe(32), time.time()
        with self.verrou:
            while self.gardes:
                ancien = next(iter(self.gardes))  # le premier gardé est le premier à expirer
                if self.gardes[ancien][0] > maintenant and len(self.gardes) < DEFIS_MAXIMUM:
                    break
                del self.gardes[ancien]
            self.gardes[jeton] = maintenant + DUREE_DEFI, defi
        return jeton

    def consommer(self, usage: Usage, jeton: str | None) -> Defi:
        """Retire le défi avant toute vérification : il ne sert qu'une fois, même si elle échoue."""
        with self.verrou:
            expire_le, defi = self.gardes.pop(jeton or "", (0, None))
        if defi is None or defi.usage != usage or expire_le <= time.time():
            raise Refus("La demande a expiré. Réessayez.")
        return defi


class Essais:
    """Compte les essais de chaque clé, une adresse ou un compte par exemple, et les refuse quand il y en a trop."""

    def __init__(self, maximum: int = ESSAIS_MAXIMUM, duree: int = DUREE_ESSAIS, refus: str = TROP_D_ESSAIS) -> None:
        self.maximum, self.duree, self.refus = maximum, duree, refus
        self.verrou = threading.Lock()
        self.dates: dict[str, list[float]] = {}

    def _recents(self) -> dict[str, list[float]]:
        debut = time.time() - self.duree
        recents = {cle: [d for d in dates if d > debut] for cle, dates in self.dates.items()}
        self.dates = {cle: dates for cle, dates in recents.items() if dates}
        return self.dates

    def verifier(self, cle: str) -> None:
        """À appeler avant l'essai : un essai juste est refusé aussi, sinon un robot ne serait pas freiné."""
        debut = time.time() - self.duree
        with self.verrou:  # sans parcourir les autres clés : un robot peut en remplir des milliers
            if sum(date > debut for date in self.dates.get(cle, [])) >= self.maximum:
                raise Refus(self.refus, 429)

    def noter(self, cle: str) -> None:
        with self.verrou:
            self.dates.setdefault(cle, []).append(time.time())

    def oublier(self) -> None:
        """Retire les essais trop anciens, dont la clé est parfois une adresse IP."""
        with self.verrou:
            self._recents()

    def nombre_de_cles(self) -> int:
        with self.verrou:
            return len(self._recents())
