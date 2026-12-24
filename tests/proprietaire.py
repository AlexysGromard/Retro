"""Clé des positions d'un utilisateur, qui n'existe normalement que dans son navigateur (site/src/donnees/cle.ts)."""

import os
import struct
from base64 import urlsafe_b64decode

from appareil import b64
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from retro import positions


class Proprietaire:
    def __init__(self):
        self.privee = ec.generate_private_key(ec.SECP256R1())
        self.publique = self.privee.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)

    def protection(self):
        """Ce que le navigateur envoie. Le serveur ne peut pas ouvrir l'enveloppe : ici, son contenu est quelconque."""
        return {"publique": b64(self.publique), "enveloppe": b64(os.urandom(positions.TAILLE_ENVELOPPE))}

    def ouvrir(self, vehicule, chiffree):
        if isinstance(chiffree, str):
            chiffree = urlsafe_b64decode(chiffree + "==")
        return struct.unpack(">dd", positions.SUITE.decrypt(chiffree, self.privee, info=positions.contexte(vehicule)))
