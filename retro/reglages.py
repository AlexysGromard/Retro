"""Réglages lus dans les variables d'environnement."""

import os
from dataclasses import dataclass
from pathlib import Path

# ENF-10 : pas plus d'un relevé toutes les 5 minutes par véhicule
INTERVALLE_MINIMUM = 300


@dataclass(frozen=True)
class Reglages:
    base: Path
    coffre: Path
    intervalle: int
    port: int = 8000
    adresse: str = "127.0.0.1"

    @classmethod
    def depuis_environnement(cls) -> "Reglages":
        intervalle = int(os.environ.get("RETRO_INTERVALLE", "600"))
        if intervalle < INTERVALLE_MINIMUM:
            raise ValueError(
                f"RETRO_INTERVALLE doit valoir au moins {INTERVALLE_MINIMUM} secondes, "
                "pour ne pas solliciter Renault trop souvent."
            )
        return cls(
            base=Path(os.environ.get("RETRO_BASE", "donnees/retro.sqlite")),
            coffre=Path(os.environ.get("RETRO_COFFRE", "secrets/renault.json")),
            intervalle=intervalle,
            port=int(os.environ.get("RETRO_PORT", "8000")),
            # Réservé à compose.yaml : il n'y a pas encore de comptes, donc ouvrir une autre
            # adresse montrerait la position de la voiture à tout le réseau
            adresse=os.environ.get("RETRO_ADRESSE", "127.0.0.1"),
        )
