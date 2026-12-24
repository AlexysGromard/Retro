"""Réglages lus dans les variables d'environnement."""

import os
import re
from dataclasses import dataclass
from ipaddress import ip_network
from pathlib import Path

from retro.coffre import Coffre

# ENF-10 : pas plus d'un relevé toutes les 5 minutes par véhicule
INTERVALLE_MINIMUM = 300
# Telle que le navigateur l'écrit : sans chemin ni « / » final. Les passkeys refusent les adresses IP,
# et une connexion sans HTTPS n'est sûre que sur l'ordinateur lui-même.
ORIGINE = re.compile(r"http://localhost(:\d+)?|https://([a-z0-9-]+\.)+[a-z]{2,}(:\d+)?")


@dataclass(frozen=True)
class Mentions:
    """Qui répond des données, affiché sur le site (ENF-34). Vide si ce n'est pas réglé : rien n'est écrit dans le dépôt."""

    responsable: str = ""
    contact: str = ""
    hebergeur: str = ""


def lire_proxy(texte: str) -> str:
    """Adresse du serveur web placé devant Rétro, seul cru quand il dit d'où vient un visiteur.

    Croire n'importe qui laisserait un robot changer d'adresse à chaque essai, et contourner les limites (ENF-08).
    """
    try:
        if texte and (reseau := ip_network(texte)).num_addresses > 1 and not reseau.is_private:
            raise ValueError
    except ValueError:
        raise ValueError(
            "RETRO_PROXY doit être l'adresse IP du serveur web placé devant Rétro, ou son réseau privé, par exemple 172.18.0.1."
        ) from None
    return texte


@dataclass(frozen=True)
class Reglages:
    base: Path
    cles: Path
    intervalle: int
    port: int = 8000
    adresse: str = "127.0.0.1"
    origine: str = "http://localhost:8000"
    mentions: Mentions = Mentions()
    proxy: str = ""

    @property
    def coffre(self) -> Coffre:
        return Coffre(self.base, self.cles)

    @classmethod
    def depuis_environnement(cls) -> "Reglages":
        intervalle = int(os.environ.get("RETRO_INTERVALLE", "300"))
        if intervalle < INTERVALLE_MINIMUM:
            raise ValueError(
                f"RETRO_INTERVALLE doit valoir au moins {INTERVALLE_MINIMUM} secondes, "
                "pour ne pas solliciter Renault trop souvent."
            )
        port = int(os.environ.get("RETRO_PORT", "8000"))
        origine = os.environ.get("RETRO_ORIGINE") or f"http://localhost:{port}"
        if not ORIGINE.fullmatch(origine):
            raise ValueError(
                "RETRO_ORIGINE doit être l'adresse du site, par exemple https://retro.exemple.fr ou http://localhost:8000."
            )
        # Le navigateur n'écrit pas le port habituel
        origine = origine.removesuffix(":443" if origine.startswith("https") else ":80")
        return cls(
            base=Path(os.environ.get("RETRO_BASE", "donnees/retro.sqlite")),
            # Hors du dossier du projet, pour qu'une copie de celui-ci ne donne pas accès aux voitures (ENF-03)
            cles=Path(os.environ.get("RETRO_CLES") or Path.home() / ".config/retro/cles"),
            intervalle=intervalle,
            port=port,
            # Réservé à compose.yaml : ailleurs, le site doit rester derrière HTTPS
            adresse=os.environ.get("RETRO_ADRESSE", "127.0.0.1"),
            origine=origine,
            mentions=Mentions(*(os.environ.get(f"RETRO_{nom}", "").strip() for nom in ("RESPONSABLE", "CONTACT", "HEBERGEUR"))),
            proxy=lire_proxy(os.environ.get("RETRO_PROXY", "").strip()),
        )
