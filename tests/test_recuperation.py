"""Gestion des passkeys et codes de récupération (EF-47, EF-48)."""

import os
import sqlite3
from contextlib import closing

import pytest
from appareil import Appareil, b64
from proprietaire import Proprietaire

from retro.comptes import DUREE_CONFIRMATION, PRECISION_UTILISATION, Comptes, Session
from retro.defis import DUREE_DEFI, DUREE_ESSAIS, ESSAIS_MAXIMUM, Defi, Defis, Refus
from retro.positions import TAILLE_ENVELOPPE, Protection

ORIGINE = "http://localhost:8000"


@pytest.fixture
def comptes(tmp_path):
    return Comptes(tmp_path / "b.sqlite", ORIGINE)


@pytest.fixture
def compte(comptes):
    """Compte avec une passkey et dix codes : l'appareil, la session et les preuves tirées des codes."""
    appareil = Appareil()
    jeton, options = comptes.commencer_inscription()
    session = comptes.terminer_inscription(jeton, appareil.creer(options))
    preuves = dix()
    comptes.remplacer_codes(session, preuves)
    return appareil, session, preuves


def dix():
    return [os.urandom(32) for _ in range(10)]


def lire(comptes, session):
    return comptes.compte(comptes.session(session))


def connecter(comptes, appareil, session=None):
    jeton, options = comptes.commencer_connexion(comptes.session(session))
    return comptes.terminer_connexion(jeton, appareil.signer(options))


def recuperer(comptes, preuve, appareil=None):
    jeton, options = comptes.commencer_recuperation(preuve, "ici")
    return comptes.terminer_recuperation(jeton, (appareil or Appareil()).creer(options))


def test_un_code_rouvre_le_compte_une_seule_fois(comptes, compte):
    _, ancienne, preuves = compte
    utilisateur, appareil = comptes.session(ancienne).utilisateur, Appareil()
    session = recuperer(comptes, preuves[0], appareil)
    assert comptes.session(session).utilisateur == utilisateur
    assert comptes.session(ancienne) is None  # peut-être celle d'un voleur
    with pytest.raises(Refus, match="code"):
        comptes.commencer_recuperation(preuves[0], "ici")
    assert lire(comptes, session)["codesRestants"] == 9
    assert comptes.session(connecter(comptes, appareil)).utilisateur == utilisateur


def test_code_garde_si_l_appareil_ne_cree_pas_de_passkey(comptes, compte):
    _, _, preuves = compte
    jeton, options = comptes.commencer_recuperation(preuves[0], "ici")
    with pytest.raises(Exception, match="verif"):
        comptes.terminer_recuperation(jeton, Appareil().creer(options, verifie=False))
    assert comptes.session(recuperer(comptes, preuves[0]))


def test_code_utilise_ou_remplace_pendant_une_recuperation(comptes, compte):
    _, _, preuves = compte
    demandes = [comptes.commencer_recuperation(preuves[0], "ici") for _ in range(2)]
    session = comptes.terminer_recuperation(demandes[0][0], Appareil().creer(demandes[0][1]))
    with pytest.raises(Refus, match="code"):
        comptes.terminer_recuperation(demandes[1][0], Appareil().creer(demandes[1][1]))
    jeton, options = comptes.commencer_recuperation(preuves[1], "ici")
    comptes.remplacer_codes(session, dix())
    with pytest.raises(Refus, match="code"):
        comptes.terminer_recuperation(jeton, Appareil().creer(options))
    assert lire(comptes, session)["codesRestants"] == 10  # aucun nouveau code n'est perdu
    assert len(lire(comptes, session)["passkeys"]) == 2


def test_nouveaux_codes_annulent_les_anciens(comptes, compte):
    _, _, preuves = compte
    session, nouvelles = recuperer(comptes, preuves[0]), dix()
    comptes.remplacer_codes(session, nouvelles)
    for ancienne in preuves[:2]:
        with pytest.raises(Refus, match="code"):
            comptes.commencer_recuperation(ancienne, "ici")
    assert lire(comptes, session)["codesRestants"] == 10 and recuperer(comptes, nouvelles[0])


def test_rappel_tant_que_les_codes_ne_sont_pas_en_lieu_sur(comptes, compte):
    # La page a pu être fermée avant de les noter
    _, session, preuves = compte
    assert not lire(comptes, session)["codesGardes"]
    comptes.garder_codes(session, preuves[0])
    assert lire(comptes, session)["codesGardes"]
    comptes.remplacer_codes(session, dix())
    assert not lire(comptes, session)["codesGardes"]
    # La page des anciens codes est restée ouverte dans un autre onglet
    with pytest.raises(Refus, match="remplacés"):
        comptes.garder_codes(session, preuves[0])
    assert not lire(comptes, session)["codesGardes"]


def test_preuves_absentes_de_la_base(comptes, compte):
    contenu = b"".join(f.read_bytes() for f in comptes.chemin.parent.glob("b.sqlite*"))
    assert not any(preuve in contenu or b64(preuve).encode() in contenu for preuve in compte[2])


def test_essais_rates_limites(comptes, compte, avancer):
    for _ in range(ESSAIS_MAXIMUM):
        with pytest.raises(Refus, match="code"):
            comptes.commencer_recuperation(os.urandom(32), "ici")
    # Même un bon code : sinon, un robot pourrait continuer à chercher aussi vite
    with pytest.raises(Refus, match="Trop d'essais") as refus:
        comptes.commencer_recuperation(compte[2][0], "ici")
    assert refus.value.statut == 429
    assert comptes.commencer_recuperation(compte[2][0], "ailleurs")
    avancer(DUREE_ESSAIS)
    assert recuperer(comptes, compte[2][0])


def test_demandes_en_cours_limitees(monkeypatch, avancer):
    monkeypatch.setattr("retro.defis.DEFIS_MAXIMUM", 3)
    defis = Defis()
    jetons = [defis.garder(Defi("connexion", bytes([i]))) for i in range(4)]
    with pytest.raises(Refus, match="expiré"):  # la plus ancienne laisse sa place
        defis.consommer("connexion", jetons[0])
    assert defis.consommer("connexion", jetons[1]).valeur == b"\x01"
    avancer(DUREE_DEFI)
    defis.garder(Defi("connexion", b""))
    assert len(defis.gardes) == 1


def ajouter(comptes, session, appareil):
    jeton, options = comptes.commencer_ajout(session)
    comptes.terminer_ajout(session, jeton, appareil.creer(options))
    return options


def test_seconde_passkey_du_meme_compte(comptes, compte):
    _, session, _ = compte
    seconde = Appareil(modele="fbfc3007-154e-4ecc-8c0b-6e020557d7bd")
    options = ajouter(comptes, session, seconde)
    assert len(options["excludeCredentials"]) == 1  # l'appareil refuse d'en créer une deuxième
    autre = connecter(comptes, seconde)
    assert comptes.session(autre).utilisateur == comptes.session(session).utilisateur
    premiere, ajoutee = lire(comptes, autre)["passkeys"]
    assert (premiere["nom"], ajoutee["nom"]) == ("Passkey", "Apple")
    assert premiere["utiliseeLe"] is None and ajoutee["utiliseeLe"]
    assert (premiere["actuelle"], ajoutee["actuelle"]) == (False, True)
    with pytest.raises(Refus, match="déjà"):
        ajouter(comptes, session, seconde)


def test_ajout_commence_par_un_autre_compte(comptes, compte):
    _, session, _ = compte
    jeton, options = comptes.commencer_ajout(session)
    with comptes.modifier() as cnx:
        cnx.execute("INSERT INTO utilisateurs (id, identifiant, identifiant_passkey, cree_le) VALUES (9, 'retro-autre', x'09', '2026-12-24')")
        cnx.execute("INSERT INTO passkeys (id, utilisateur_id, identifiant_cle, cle_publique, compteur, creee_le, nom) "
                    "VALUES (9, 9, x'09', x'09', 0, '2026-12-24', 'La sienne')")
        autre = comptes._ouvrir_session(cnx, 9, 9)
    with pytest.raises(Refus, match="expiré"):
        comptes.terminer_ajout(autre, jeton, Appareil().creer(options))
    assert len(lire(comptes, autre)["passkeys"]) == 1


def test_changement_refuse_si_la_session_vient_d_etre_fermee(comptes, compte):
    # Un voleur a commencé un ajout, puis le propriétaire récupère son compte
    _, volee, preuves = compte
    jeton, options = comptes.commencer_ajout(volee)
    session = recuperer(comptes, preuves[0])
    for changement in (
        lambda: comptes.terminer_ajout(volee, jeton, Appareil().creer(options)),
        lambda: comptes.renommer_passkey(volee, 1, "x"),
        lambda: comptes.supprimer_passkey(volee, 2),
        lambda: comptes.remplacer_codes(volee, dix()),
        lambda: comptes.garder_codes(volee, preuves[1]),
    ):
        with pytest.raises(Refus) as refus:
            changement()
        assert refus.value.statut == 401
    assert len(lire(comptes, session)["passkeys"]) == 2 and lire(comptes, session)["codesRestants"] == 9


def test_renommer(comptes, compte):
    _, session, _ = compte
    (passkey,) = lire(comptes, session)["passkeys"]
    comptes.renommer_passkey(session, passkey["id"], "Mon téléphone")
    assert lire(comptes, session)["passkeys"][0]["nom"] == "Mon téléphone"


def test_passkey_d_un_autre_compte_intouchable(comptes, compte):
    _, session, _ = compte
    with comptes.ouvrir() as cnx:
        cnx.execute("INSERT INTO utilisateurs (id, identifiant, identifiant_passkey, cree_le) VALUES (9, 'retro-autre', x'09', '2026-12-24')")
        cnx.execute("INSERT INTO passkeys (id, utilisateur_id, identifiant_cle, cle_publique, compteur, creee_le, nom) "
                    "VALUES (9, 9, x'09', x'09', 0, '2026-12-24', 'La sienne')")
    for changement in (lambda: comptes.renommer_passkey(session, 9, "x"), lambda: comptes.supprimer_passkey(session, 9)):
        with pytest.raises(Refus) as refus:
            changement()
        assert refus.value.statut == 404
    with comptes.ouvrir() as cnx:
        assert cnx.execute("SELECT nom FROM passkeys WHERE id = 9").fetchall() == [("La sienne",)]


def test_supprimer_ferme_les_autres_sessions(comptes, compte):
    premier, session, _ = compte
    perdu = Appareil()
    ajouter(comptes, session, perdu)
    session_perdue, troisieme = connecter(comptes, perdu), connecter(comptes, premier)
    seconde = lire(comptes, session)["passkeys"][1]["id"]
    comptes.supprimer_passkey(session, seconde)
    assert comptes.session(session) and not comptes.session(session_perdue) and not comptes.session(troisieme)
    with pytest.raises(Refus, match="aucun compte"):
        connecter(comptes, perdu)


def trier(comptes, session, perdues):
    etat = lire(comptes, session)
    gardees = [p["id"] for p in etat["passkeys"] if p["id"] not in perdues]
    comptes.verifier_passkeys(session, perdues, gardees, attendu=etat["identifiant"])


def test_anciennes_passkeys_a_verifier_apres_un_code(comptes, compte):
    perdu, ancienne, preuves = compte
    assert not lire(comptes, ancienne)["aVerifier"]
    session = recuperer(comptes, preuves[0])
    etat = lire(comptes, session)
    assert etat["aVerifier"] and [p["parCode"] for p in etat["passkeys"]] == [False, True]
    # Le rappel reste, même vu depuis l'ancienne passkey : c'est peut-être un voleur qui a utilisé le code
    assert lire(comptes, connecter(comptes, perdu))["aVerifier"]
    vieille = etat["passkeys"][0]["id"]
    trier(comptes, session, [vieille])
    etat = lire(comptes, session)
    assert not etat["aVerifier"] and [p["actuelle"] for p in etat["passkeys"]] == [True]
    with pytest.raises(Refus, match="aucun compte"):
        connecter(comptes, perdu)


def test_garder_toutes_ses_passkeys_apres_un_code(comptes, compte):
    appareil, _, preuves = compte
    session = recuperer(comptes, preuves[0])
    trier(comptes, session, [])
    etat = lire(comptes, session)
    assert not etat["aVerifier"] and len(etat["passkeys"]) == 2 and connecter(comptes, appareil)


def test_rien_a_verifier_une_fois_l_autre_passkey_supprimee(comptes, compte):
    appareil, _, preuves = compte
    session = recuperer(comptes, preuves[0])
    comptes.supprimer_passkey(session, lire(comptes, session)["passkeys"][0]["id"])
    assert not lire(comptes, session)["aVerifier"]
    # La passkey ajoutée par un voleur est supprimée depuis l'ancienne
    session = recuperer(comptes, preuves[1])
    ajouter(comptes, session, appareil)
    session = connecter(comptes, appareil)
    volee = next(p["id"] for p in lire(comptes, session)["passkeys"] if p["parCode"])
    comptes.supprimer_passkey(session, volee)
    # La question reste posée pour les autres : supprimer celle du code ne dit rien d'un appareil perdu
    assert lire(comptes, session)["aVerifier"] and len(lire(comptes, session)["passkeys"]) == 2


def test_ajouter_une_passkey_ne_repose_pas_la_question(comptes, compte):
    _, _, preuves = compte
    session = recuperer(comptes, preuves[0])
    comptes.supprimer_passkey(session, lire(comptes, session)["passkeys"][0]["id"])
    ajouter(comptes, session, Appareil())
    etat = lire(comptes, session)
    assert not etat["aVerifier"] and [p["parCode"] for p in etat["passkeys"]] == [False, False]


def test_verification_des_passkeys_tout_ou_rien(comptes, compte, avancer):
    _, _, preuves = compte
    session = recuperer(comptes, preuves[0])
    etat = lire(comptes, session)
    vieille, actuelle = (p["id"] for p in etat["passkeys"])
    for perdues, gardees, attendu, message in [
        ([vieille, actuelle], [], etat["identifiant"], "cette connexion"),
        ([vieille, 999], [actuelle], etat["identifiant"], "ont changé"),
        ([vieille], [], etat["identifiant"], "ont changé"),
        ([vieille], [actuelle], "retro-autre", "autre compte"),
    ]:
        with pytest.raises(Refus, match=message):
            comptes.verifier_passkeys(session, perdues, gardees, attendu=attendu)
        assert lire(comptes, session) == etat
    avancer(DUREE_CONFIRMATION)
    with pytest.raises(Refus, match="Confirmez"):
        comptes.verifier_passkeys(session, [], [vieille, actuelle], attendu=etat["identifiant"])
    assert lire(comptes, session)["aVerifier"]


def test_passkey_ajoutee_par_un_voleur_pendant_la_verification(comptes, compte):
    vole, _, preuves = compte
    session = recuperer(comptes, preuves[0])
    etat = lire(comptes, session)
    vieille, actuelle = (p["id"] for p in etat["passkeys"])
    ajouter(comptes, connecter(comptes, vole), Appareil())
    with pytest.raises(Refus, match="ont changé"):
        comptes.verifier_passkeys(session, [vieille], [actuelle], attendu=etat["identifiant"])
    assert lire(comptes, session)["aVerifier"] and len(lire(comptes, session)["passkeys"]) == 3


def test_deux_recuperations_de_suite_restent_visibles(comptes, compte):
    # La première est peut-être celle d'un voleur
    _, _, preuves = compte
    recuperer(comptes, preuves[0])
    session = recuperer(comptes, preuves[1])
    assert [p["parCode"] for p in lire(comptes, session)["passkeys"]] == [False, True, True]
    trier(comptes, session, [])
    assert [p["parCode"] for p in lire(comptes, session)["passkeys"]] == [False] * 3


def test_dernier_usage_d_un_code(comptes, compte):
    _, ancienne, preuves = compte
    assert lire(comptes, ancienne)["codeUtiliseLe"] is None
    comptes.commencer_recuperation(preuves[0], "ici")
    assert lire(comptes, ancienne)["codeUtiliseLe"] is None  # aucune passkey créée : il n'a pas servi
    session = recuperer(comptes, preuves[0])
    quand = lire(comptes, session)["codeUtiliseLe"]
    assert quand.endswith("+00:00")
    # Un voleur ne peut pas effacer cette trace en créant de nouveaux codes
    comptes.remplacer_codes(session, dix())
    assert lire(comptes, session)["codeUtiliseLe"] == quand


def test_ouvrir_ses_positions_avec_un_code_se_voit(comptes):
    moi = Proprietaire()
    protection = Protection(moi.publique, os.urandom(TAILLE_ENVELOPPE))
    jeton, options = comptes.commencer_inscription()
    session = comptes.terminer_inscription(jeton, Appareil().creer(options), protection)
    preuves = dix()
    comptes.remplacer_codes(session, preuves, moi.publique, [protection.enveloppe] * 10)
    comptes.ouvrir_avec_code(comptes.session(session), preuves[0])
    assert lire(comptes, session)["codeUtiliseLe"] and lire(comptes, session)["codesRestants"] == 10
    assert not lire(comptes, session)["aVerifier"]


def test_base_pleine_les_positions_s_ouvrent_encore(comptes, compte, monkeypatch, caplog):
    _, session, _ = compte
    preuves, enveloppe = dix(), os.urandom(TAILLE_ENVELOPPE)
    with comptes.ouvrir() as cnx:
        cnx.execute("UPDATE utilisateurs SET cle_positions = ?", (cle := Proprietaire().publique,))
    comptes.remplacer_codes(session, preuves, cle, [enveloppe] * 10)

    def plein():
        raise sqlite3.OperationalError("database or disk is full")

    ouverte = comptes.session(session)
    monkeypatch.setattr(comptes, "modifier", plein)
    assert comptes.ouvrir_avec_code(ouverte, preuves[0])["enveloppe"] == b64(enveloppe)
    assert "non notée" in caplog.text


def test_toujours_une_passkey_qui_marche(comptes, compte):
    # Celle de la session a marché à l'instant ; les autres sont peut-être perdues
    premier, session, _ = compte
    second = Appareil()
    ajouter(comptes, session, second)
    autre = connecter(comptes, second)
    premiere, seconde = (p["id"] for p in lire(comptes, session)["passkeys"])
    with pytest.raises(Refus, match="cette connexion"):
        comptes.supprimer_passkey(session, premiere)
    # Chaque session supprime la passkey de l'autre : une seule y arrive
    comptes.supprimer_passkey(session, seconde)
    with pytest.raises(Refus):
        comptes.supprimer_passkey(autre, premiere)
    assert connecter(comptes, premier)


def test_confirmation_recente_et_du_meme_compte(comptes, compte, avancer):
    appareil, session, _ = compte
    avancer(DUREE_CONFIRMATION)
    assert not comptes.session(session).confirmee
    for changement in (
        lambda: comptes.commencer_ajout(session), lambda: comptes.renommer_passkey(session, 1, "x"),
        lambda: comptes.supprimer_passkey(session, 1), lambda: comptes.remplacer_codes(session, dix()),
    ):
        with pytest.raises(Refus, match="Confirmez"):
            changement()
    _, options = comptes.commencer_connexion(comptes.session(session))
    assert len(options["allowCredentials"]) == 1  # l'appareil ne propose que les passkeys du compte
    assert comptes.session(connecter(comptes, appareil, session)).confirmee
    jeton, options = comptes.commencer_connexion(Session(utilisateur=99, passkey=1, confirmee=False))
    with pytest.raises(Refus, match="autre compte"):
        comptes.terminer_connexion(jeton, appareil.signer(options))


def test_visiter_le_site_ne_confirme_pas(comptes, compte, avancer):
    _, session, _ = compte
    avancer(PRECISION_UTILISATION)
    for _ in range(2):  # la première visite note que la session vient de servir
        assert not comptes.session(session).confirmee


def test_confirmer_avec_un_appareil_qui_ne_donne_pas_le_compte(comptes, compte):
    # La norme ne l'impose pas quand le site a déjà indiqué les passkeys attendues
    appareil, session, _ = compte
    for ouverte, accepte in ((comptes.session(session), True), (None, False)):
        jeton, options = comptes.commencer_connexion(ouverte)
        reponse = appareil.signer(options)
        del reponse["response"]["userHandle"]
        if accepte:
            assert comptes.terminer_connexion(jeton, reponse)
        else:
            with pytest.raises(ValueError, match="compte"):
                comptes.terminer_connexion(jeton, reponse)


def test_base_du_ticket_17_reprise(tmp_path):
    chemin = tmp_path / "b.sqlite"
    with closing(sqlite3.connect(chemin)) as cnx:
        cnx.executescript("""
            CREATE TABLE utilisateurs (id INTEGER PRIMARY KEY AUTOINCREMENT, identifiant TEXT NOT NULL UNIQUE,
                identifiant_passkey BLOB NOT NULL UNIQUE, cree_le TEXT NOT NULL);
            CREATE TABLE passkeys (id INTEGER PRIMARY KEY,
                utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs (id) ON DELETE CASCADE,
                identifiant_cle BLOB NOT NULL UNIQUE, cle_publique BLOB NOT NULL, compteur INTEGER NOT NULL, creee_le TEXT NOT NULL);
            CREATE TABLE defis (empreinte BLOB PRIMARY KEY, usage TEXT NOT NULL, defi BLOB NOT NULL, identifiant TEXT,
                identifiant_passkey BLOB, expire_le INTEGER NOT NULL);
            CREATE TABLE sessions (empreinte BLOB PRIMARY KEY,
                utilisateur_id INTEGER NOT NULL REFERENCES utilisateurs (id) ON DELETE CASCADE,
                ouverte_le INTEGER NOT NULL, utilisee_le INTEGER NOT NULL);
            INSERT INTO utilisateurs VALUES (1, 'retro-abc234', x'01', '2026-12-23T22:00:00+00:00');
            INSERT INTO passkeys VALUES (1, 1, x'02', x'03', 0, '2026-12-23T22:00:00+00:00');
            INSERT INTO sessions VALUES (x'04', 1, 1, 1);
        """)
    for _ in range(2):  # premier lancement après la mise à jour, puis les suivants
        comptes = Comptes(chemin, ORIGINE)
    assert comptes.compte(Session(utilisateur=1, passkey=1, confirmee=True)) == {
        "identifiant": "retro-abc234", "confirme": True, "codesRestants": 0, "codesGardes": False,
        "codesOuvrentPositions": False, "codeUtiliseLe": None, "aVerifier": False, "moisPositions": 12, "publique": None, "positions": "sans_cle",
        "passkeys": [
            {"id": 1, "nom": "Passkey", "creeeLe": "2026-12-23T22:00:00+00:00", "utiliseeLe": None, "actuelle": True, "parCode": False,
             "ouvrePositions": False}
        ],
    }
    with comptes.ouvrir() as cnx:  # se reconnecter une fois : on ne sait pas quelle passkey les a ouvertes
        assert cnx.execute("SELECT * FROM sessions").fetchall() == []
