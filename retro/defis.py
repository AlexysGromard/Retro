"""Demandes en cours, gardées en mémoire : un seul programme sert l'API, et un redémarrage les annule."""

import secrets
import threading
import time
from dataclasses import dataclass
from typing import Literal

DUREE_DEFI = 5 * 60
# Freine un robot qui essaie des codes au hasard (ENF-08), même si leur longueur suffit à les protéger
ESSAIS_MAXIMUM = 10
DUREE_ESSAIS = 15 * 60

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
            self.gardes = {j: garde for j, garde in self.gardes.items() if garde[0] > maintenant}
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
    """Compte les essais ratés de chaque adresse. Un code valable passe toujours : personne ne peut bloquer le propriétaire."""

    def __init__(self) -> None:
        self.verrou = threading.Lock()
        self.dates: dict[str, list[float]] = {}

    def noter(self, adresse: str) -> None:
        maintenant = time.time()
        with self.verrou:
            recents = {a: [d for d in dates if d > maintenant - DUREE_ESSAIS] for a, dates in self.dates.items()}
            self.dates = {a: dates for a, dates in recents.items() if dates}
            essais = self.dates.setdefault(adresse, [])
            if len(essais) >= ESSAIS_MAXIMUM:
                raise Refus("Trop d'essais. Réessayez dans un quart d'heure.", 429)
            essais.append(maintenant)
