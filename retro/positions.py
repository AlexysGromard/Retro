"""Positions chiffrées pour leur propriétaire : Rétro sait les écrire, pas les relire (R-3, R-7).

Le navigateur de l'utilisateur crée la paire de clés (site/src/donnees/cle.ts). Le serveur garde la clé publique, et la
clé privée dans des « enveloppes » que seuls une passkey ou un code de récupération ouvrent, toujours dans le navigateur.

Chiffrement HPKE (RFC 9180), sur la courbe P-256 que tous les navigateurs connaissent.
"""

import struct
from base64 import urlsafe_b64encode
from dataclasses import dataclass

from cryptography.hazmat.primitives import hpke
from cryptography.hazmat.primitives.asymmetric.ec import SECP256R1, EllipticCurvePublicKey

SUITE = hpke.Suite(hpke.KEM.P256, hpke.KDF.HKDF_SHA256, hpke.AEAD.AES_256_GCM)
# Clé publique non compressée, puis enveloppe : 12 octets au hasard, les deux clés (32 + 65) et le sceau AES-GCM (16)
TAILLE_CLE, TAILLE_ENVELOPPE = 65, 125
# Correction d'un plein, écrite par le navigateur (site/src/donnees/cle.ts) : clé éphémère, 256 octets et sceau. Toujours la
# même taille, pour ne donner aucun indice sur la station.
TAILLE_CORRECTION = 65 + 256 + 16
# Une même passkey donne parfois un autre secret, selon l'appareil ou la façon de s'en servir (sur place ou par QR code)
ENVELOPPES_MAXIMUM = 4


@dataclass(frozen=True)
class Protection:
    """Ce que le navigateur envoie pour qu'une passkey ouvre les positions."""

    publique: bytes
    enveloppe: bytes


def ajouter_enveloppe(existantes: bytes | None, neuve: bytes) -> bytes:
    """Enveloppes d'une passkey, à la suite. Le serveur ne sait pas laquelle s'ouvre : la première n'est jamais écartée."""
    debut, suite = (existantes or b"")[:TAILLE_ENVELOPPE], (existantes or b"")[TAILLE_ENVELOPPE:]
    if not debut:
        return neuve
    return debut + (suite + neuve)[-(ENVELOPPES_MAXIMUM - 1) * TAILLE_ENVELOPPE :]


def encoder(octets: bytes) -> str:
    return urlsafe_b64encode(octets).rstrip(b"=").decode()


def decrire(publique: bytes | None, enveloppe: bytes | None) -> dict[str, str | None]:
    """Clé d'un compte, telle que le navigateur la reçoit."""

    return {"publique": publique and encoder(publique), "enveloppe": enveloppe and encoder(enveloppe)}


def lire_cle(publique: bytes) -> EllipticCurvePublicKey:
    if len(publique) != TAILLE_CLE:
        raise ValueError("clé publique de taille inattendue")
    return EllipticCurvePublicKey.from_encoded_point(SECP256R1(), publique)


def contexte(vehicule: int) -> bytes:
    """Une position déplacée dans la base vers une autre voiture ne s'ouvre pas."""
    return f"retro position v1 {vehicule}".encode()


def chiffrer(publique: bytes, vehicule: int, latitude: float, longitude: float) -> bytes:
    # Toujours 16 octets : une longueur variable donnerait un indice sur les coordonnées
    return SUITE.encrypt(struct.pack(">dd", latitude, longitude), lire_cle(publique), info=contexte(vehicule))
