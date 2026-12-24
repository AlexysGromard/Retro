"""Lancement en une commande, dans un vrai processus. Sans accès enregistré, rien n'est envoyé à Renault."""

import asyncio
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import replace

import pytest

from retro import api
from retro.defis import ESSAIS_MAXIMUM
from retro.reglages import Mentions, Reglages


def port_libre():
    with socket.create_server(("127.0.0.1", 0)) as prise:
        return prise.getsockname()[1]


@pytest.fixture
def lancer(tmp_path):
    processus = []

    def lancer(module="retro", **variables):
        # Dossier déjà créé : sinon, sur Mac, le retirer des sauvegardes prend dix secondes au premier lancement
        (tmp_path / "cles").mkdir(mode=0o700, exist_ok=True)
        env = os.environ | {
            "RETRO_BASE": str(tmp_path / "b.sqlite"),
            "RETRO_CLES": str(tmp_path / "cles"),
            "PYTHONUNBUFFERED": "1",
        }
        p = subprocess.Popen(
            [sys.executable, "-m", module], env=env | variables, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        )
        processus.append(p)
        return p

    yield lancer
    for p in processus:
        if p.poll() is None:
            p.kill()
        p.communicate()


def attendre_api(port):
    """Première réponse de l'API : son code et son contenu."""
    fin = time.monotonic() + 15
    while True:
        try:
            with urllib.request.urlopen(f"http://localhost:{port}/api/vehicules", timeout=2) as reponse:
                return reponse.status, json.load(reponse)
        except urllib.error.HTTPError as exc:
            return exc.code, json.load(exc)
        except OSError:
            assert time.monotonic() < fin, "Rétro ne répond pas"
            time.sleep(0.05)


@pytest.mark.parametrize("arret", [signal.SIGINT, signal.SIGTERM], ids=lambda s: s.name)
def test_une_commande_lance_et_arrete_tout(lancer, arret):
    port = port_libre()
    p = lancer(RETRO_PORT=str(port), RETRO_RESPONSABLE="Camille Exemple")
    code, contenu = attendre_api(port)
    assert code == 401 and "Connectez-vous" in contenu["detail"]  # aucune donnée sans session
    with urllib.request.urlopen(f"http://localhost:{port}/api/mentions") as reponse:
        assert json.load(reponse)["responsable"] == "Camille Exemple"
    while "sur le site" not in (ligne := p.stdout.readline()):  # ce qui manque
        assert ligne, "rien n'explique comment connecter sa voiture"
    p.send_signal(arret)
    sortie, _ = p.communicate(timeout=10)
    assert p.returncode in (0, -signal.SIGTERM)
    assert "Rétro est arrêté" in sortie and "Traceback" not in sortie
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=1)


def test_port_deja_pris_rien_ne_demarre(lancer):
    with socket.create_server(("127.0.0.1", 0)) as occupe:
        port = occupe.getsockname()[1]
        p = lancer(RETRO_PORT=str(port))
        sortie, _ = p.communicate(timeout=15)
    assert p.returncode == 1
    assert str(port) in sortie and "déjà" in sortie and "Traceback" not in sortie
    # Un second Rétro doublerait les appels à Renault (ENF-10) : son collecteur ne doit pas démarrer
    assert "Collecteur" not in sortie


@pytest.fixture
def reglages(tmp_path):
    return Reglages(base=tmp_path / "b.sqlite", cles=tmp_path / "cles", intervalle=600, port=port_libre())


def test_base_inutilisable_expliquee_au_lancement(reglages, caplog):
    reglages.base.write_text("ceci n'est pas une base SQLite, mais un fichier quelconque" * 20)
    assert api.servir(reglages) == 1
    assert str(reglages.base) in caplog.text and "Traceback" not in caplog.text


def test_panne_de_la_collecte_arrete_le_site(reglages, caplog):
    async def en_panne(arret):
        raise RuntimeError("erreur imprévue")

    assert api.servir(reglages, en_panne) == 1
    assert "erreur imprévue" in caplog.text


def test_arret_rapide_meme_si_renault_ne_repond_pas(reglages, monkeypatch):
    monkeypatch.setattr(api, "DELAI_ARRET", 0.1)
    fermetures = []

    async def bloquee(arret):
        signal.raise_signal(signal.SIGINT)
        try:
            await asyncio.sleep(60)  # requête en cours, qui ne regarde pas la demande d'arrêt
        finally:
            fermetures.append("base")

    debut = time.monotonic()
    assert api.servir(reglages, bloquee) == 0
    assert time.monotonic() - debut < 5 and fermetures == ["base"]


@pytest.mark.parametrize(
    ("origine", "contact", "prevenu"),
    [("https://retro.exemple.fr", "", True), ("https://retro.exemple.fr", "a@exemple.fr", False), ("http://localhost:8000", "", False)],
)
def test_mentions_manquantes_signalees_en_ligne(reglages, caplog, origine, contact, prevenu):
    async def arreter(arret):
        signal.raise_signal(signal.SIGINT)

    mentions = Mentions("Camille Exemple", contact, "Hébergeur")
    assert api.servir(replace(reglages, origine=origine, mentions=mentions), arreter) == 0
    assert ("RETRO_CONTACT" in caplog.text) == prevenu


@pytest.mark.parametrize(("proxy", "separes"), [("127.0.0.1", True), ("192.0.2.1", False)])
def test_essais_comptes_par_visiteur_derriere_le_proxy(lancer, proxy, separes):
    """Sans le bon proxy, tout le monde a la même adresse : les essais d'un robot bloqueraient les autres."""
    port = port_libre()
    lancer("retro.api", RETRO_PORT=str(port), RETRO_PROXY=proxy)
    attendre_api(port)

    def essayer(adresse):
        demande = urllib.request.Request(
            f"http://localhost:{port}/api/recuperation/options",
            data=json.dumps({"preuve": "A" * 43}).encode(),
            # Un robot peut écrire ce qu'il veut avant l'adresse ajoutée par le proxy
            headers={"Origin": f"http://localhost:{port}", "Content-Type": "application/json", "X-Forwarded-For": f"192.0.2.99, {adresse}"},
        )
        with pytest.raises(urllib.error.HTTPError) as erreur:
            urllib.request.urlopen(demande, timeout=5)
        return erreur.value.code

    assert [essayer("198.51.100.1") for _ in range(ESSAIS_MAXIMUM + 1)] == [403] * ESSAIS_MAXIMUM + [429]
    assert essayer("198.51.100.2") == (403 if separes else 429)


@pytest.mark.parametrize(
    ("origine", "proxy", "prevenu"),
    [("https://retro.exemple.fr", "", True), ("https://retro.exemple.fr", "172.18.0.1", False), ("http://localhost:8000", "", False)],
)
def test_proxy_manquant_signale_en_ligne(reglages, caplog, origine, proxy, prevenu):
    async def arreter(arret):
        signal.raise_signal(signal.SIGINT)

    assert api.servir(replace(reglages, origine=origine, proxy=proxy), arreter) == 0
    assert ("RETRO_PROXY" in caplog.text) == prevenu
