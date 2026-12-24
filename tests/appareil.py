"""Appareil factice : crée une passkey et signe les demandes de connexion, comme un téléphone ou un ordinateur."""

import hashlib
import json
import os
import struct
from base64 import urlsafe_b64decode, urlsafe_b64encode
from uuid import UUID

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

PRESENT, VERIFIE, CLE_JOINTE = 0x01, 0x04, 0x40


def b64(octets):
    return urlsafe_b64encode(octets).rstrip(b"=").decode()


class Appareil:
    def __init__(self, origine="http://localhost:8000", modele="00000000-0000-0000-0000-000000000000"):
        self.origine = origine
        self.modele = UUID(modele).bytes  # « AAGUID » : le gestionnaire qui garde la passkey
        self.cle = ec.generate_private_key(ec.SECP256R1())
        n = self.cle.public_key().public_numbers()
        self.cose = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")})
        self.identifiant = os.urandom(32)
        self.compte = None
        self.compteur = 0  # reste à 0 sur les passkeys synchronisées

    def _donnees(self, domaine, verifie, suite=b"", drapeaux=0):
        drapeaux |= PRESENT | (VERIFIE if verifie else 0)
        return hashlib.sha256(domaine.encode()).digest() + bytes([drapeaux]) + struct.pack(">I", self.compteur) + suite

    def _reponse(self, genre, options, **contenu):
        client = {"type": genre, "challenge": options["challenge"], "origin": self.origine, "crossOrigin": False}
        contenu = {"clientDataJSON": json.dumps(client).encode()} | contenu
        return {
            "id": b64(self.identifiant),
            "rawId": b64(self.identifiant),
            "type": "public-key",
            "response": {nom: b64(valeur) for nom, valeur in contenu.items()},
            "clientExtensionResults": {},
        }

    def creer(self, options, verifie=True):
        jointe = self.modele + struct.pack(">H", len(self.identifiant)) + self.identifiant + self.cose
        donnees = self._donnees(options["rp"]["id"], verifie, jointe, CLE_JOINTE)
        self.compte = urlsafe_b64decode(options["user"]["id"] + "==")
        return self._reponse(
            "webauthn.create", options, attestationObject=cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": donnees})
        )

    def signer(self, options, verifie=True):
        reponse = self._reponse("webauthn.get", options)
        donnees = self._donnees(options["rpId"], verifie)
        client = urlsafe_b64decode(reponse["response"]["clientDataJSON"] + "==")
        signature = self.cle.sign(donnees + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        reponse["response"] |= {
            "authenticatorData": b64(donnees), "signature": b64(signature), "userHandle": b64(self.compte)
        }
        return reponse
