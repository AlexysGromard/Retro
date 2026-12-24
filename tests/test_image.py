"""Téléchargement de l'image de la voiture. Son enregistrement est dans test_collecteur.py."""

import asyncio

import pytest
from aiohttp import web
from yarl import URL

from retro import image
from retro.image import ImageRefusee, telecharger, verifier_adresse

PNG = b"\x89PNG\r\n\x1a\n" + b"voiture"
ADRESSE = "https://3dv.renault.com/ImageFromBookmark?configuration=CLIO%2FBLEU&profile=LARGE"


@pytest.mark.parametrize("adresse", [ADRESSE, "https://3dv2.renault.com/x", "https://renault.com/x"])
def test_adresse_de_renault_acceptee(adresse):
    assert verifier_adresse(adresse).host.endswith("renault.com")


@pytest.mark.parametrize("adresse", [
    "http://3dv.renault.com:443/x",
    "https://[::1%.renault.com]/x",
    "https://exemple.fr%2f.renault.com/x",
    "https://.renault.com/x",
    "https://renault.com.exemple.fr/x",
    "https://fauxrenault.com/x",
    "https://3dv.renault.com@exemple.fr/x",
    "https://moi:secret@3dv.renault.com/x",
    "https://3dv.renault.com:8443/x",
    "https://exemple.fr\\@3dv.renault.com/x",
    "https://127.0.0.1/x",
    "file:///etc/passwd",
    "//3dv.renault.com/x",
    "https://[",
    "",
    42,
])
def test_autre_adresse_refusee(adresse):
    with pytest.raises(ImageRefusee):
        verifier_adresse(adresse)


def servir(monkeypatch, repondre):
    """Télécharge l'image auprès d'un faux serveur. Renvoie l'image et les demandes reçues."""
    demandes = []

    async def noter(requete):
        demandes.append(requete)
        return await repondre(requete)

    async def scenario():
        app = web.Application()
        app.router.add_get("/{chemin:.*}", noter)
        serveur = web.AppRunner(app)
        await serveur.setup()
        site = web.TCPSite(serveur, "127.0.0.1", 0)
        await site.start()
        adresse = URL(f"http://127.0.0.1:{serveur.addresses[0][1]}/image")
        monkeypatch.setattr(image, "verifier_adresse", lambda _: adresse)
        try:
            return await telecharger(ADRESSE)
        finally:
            await serveur.cleanup()

    return asyncio.run(scenario()), demandes


def reponse(corps=PNG, **options):
    async def repondre(_):
        return web.Response(body=corps, **options)

    return repondre


def test_image_telechargee_sans_rien_dire_de_l_utilisateur(monkeypatch):
    contenu, (demande,) = servir(monkeypatch, reponse())
    assert contenu == PNG
    assert not {"Cookie", "Authorization", "Referer"} & demande.headers.keys()


@pytest.mark.parametrize("repondre", [
    reponse(status=400),
    reponse(b"<svg xmlns='http://www.w3.org/2000/svg'><script/></svg>", content_type="image/png"),
    reponse(b""),
    reponse(PNG + bytes(image.TAILLE_MAXIMALE)),
    reponse(status=302, headers={"Location": "/ailleurs"}),
], ids=["absente", "pas un PNG", "vide", "trop lourde", "redirection"])
def test_reponse_inattendue_refusee(monkeypatch, repondre):
    with pytest.raises(ImageRefusee):
        servir(monkeypatch, repondre)


def test_image_sans_fin_abandonnee(monkeypatch):
    envoye = 0

    async def sans_fin(requete):
        nonlocal envoye
        flux = web.StreamResponse()
        await flux.prepare(requete)
        await flux.write(PNG)
        while envoye < 50 * image.TAILLE_MAXIMALE:
            await flux.write(bytes(100_000))
            envoye += 100_000
        return flux

    with pytest.raises(ImageRefusee):
        servir(monkeypatch, sans_fin)
    assert envoye < 50 * image.TAILLE_MAXIMALE
