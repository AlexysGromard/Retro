"""Image de la voiture, dans sa couleur et avec ses jantes, que My Renault fournit pour chaque voiture.

Elle est téléchargée une fois puis servie par Rétro : le navigateur ne contacte pas Renault (ENF-36), et l'adresse, qui
décrit la voiture, cesse de marcher quand Renault met à jour ses modèles. L'image appartient à Renault : elle n'est
montrée qu'au propriétaire de la voiture, et n'est jamais dans le dépôt (ENF-32).
"""

import re

import aiohttp
from yarl import URL

# Les images observées sont des PNG à fond transparent de 170 à 260 Ko
SIGNATURE_PNG = b"\x89PNG\r\n\x1a\n"
# Un nom de domaine, et rien d'autre : « [::1%.renault.com] » désigne cet ordinateur
HOTE = re.compile(r"([a-z0-9-]+\.)*renault\.com")
TAILLE_MAXIMALE = 2 * 1024 * 1024
DELAI = 15


class ImageRefusee(Exception):
    """Son texte peut aller dans un journal : il ne cite jamais l'adresse."""


def verifier_adresse(adresse: object) -> URL:
    """L'adresse vient d'une réponse de Renault : elle ne doit pas pouvoir envoyer Rétro ailleurs, ou sur le réseau local."""
    try:
        url = URL(adresse)
        if url.scheme == "https" and url.port == 443 and url.user is None and HOTE.fullmatch(url.host or ""):
            return url
    except (TypeError, ValueError):
        pass
    raise ImageRefusee("adresse inattendue")


async def telecharger(adresse: str) -> bytes:
    url = verifier_adresse(adresse)
    # Session à part : ni jeton ni cookie de l'utilisateur n'est envoyé
    async with (
        aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=DELAI), cookie_jar=aiohttp.DummyCookieJar()) as web,
        web.get(url, allow_redirects=False) as reponse,
    ):
        if reponse.status != 200:
            raise ImageRefusee(f"réponse {reponse.status}")
        contenu = bytearray()
        async for morceau in reponse.content.iter_chunked(64 * 1024):
            contenu += morceau
            if len(contenu) > TAILLE_MAXIMALE:
                raise ImageRefusee("trop lourde")
    if not contenu.startswith(SIGNATURE_PNG):
        raise ImageRefusee("format inattendu")
    return bytes(contenu)
