import stat
from concurrent.futures import ThreadPoolExecutor

from retro.base import Base, Etat, creer

ETAT = Etat(kilometrage=5689, latitude=47.2, longitude=-1.5, position_le="2026-12-09T08:00:00Z", autonomie=176, carburant=9)


def test_releve_identique_non_duplique(tmp_path):
    base = Base(tmp_path / "retro.sqlite")
    vid = base.vehicule(None, "VF1TEST000000001", "Clio", "CL61VP", "GASLN", "t0")
    assert base.enregistrer(vid, ETAT, "t1") is True
    assert base.enregistrer(vid, ETAT, "t2") is False
    lignes = base.cnx.execute("SELECT horodatage, verifie_le FROM releves").fetchall()
    assert lignes == [("t1", "t2")]


def test_nouvel_etat_enregistre(tmp_path):
    base = Base(tmp_path / "retro.sqlite")
    vid = base.vehicule(None, "VF1TEST000000001", "Clio", "CL61VP", "GASLN", "t0")
    base.enregistrer(vid, ETAT, "t1")
    autre = Etat(**{**ETAT.__dict__, "kilometrage": 5702, "latitude": 47.3})
    assert base.enregistrer(vid, autre, "t2") is True
    assert base.cnx.execute("SELECT count(*) FROM releves").fetchone()[0] == 2


def test_vehicule_unique_par_compte_et_par_vin(tmp_path):
    base = Base(tmp_path / "retro.sqlite")
    base.cnx.executemany("INSERT INTO utilisateurs (id, identifiant, identifiant_passkey, cree_le) VALUES (?, ?, ?, 't0')", [(1, "retro-un", b"1"), (2, "retro-deux", b"2")])
    voiture = base.vehicule(1, "VF1A", "Clio", None, None, "t0")
    assert base.vehicule(1, "VF1A", "Clio VI", None, None, "t1") == voiture != base.vehicule(2, "VF1A", "Clio", None, None, "t1")
    assert base.cnx.execute("SELECT modele, ajoute_le FROM vehicules WHERE id = ?", (voiture,)).fetchone() == ("Clio VI", "t0")


def test_base_lisible_par_son_seul_proprietaire(tmp_path):
    chemin = tmp_path / "donnees" / "retro.sqlite"
    base = Base(chemin)
    base.vehicule(None, "VF1ATEST000001234", "Clio", None, None, "2026-12-01T08:00:00+00:00")
    assert stat.S_IMODE(chemin.parent.stat().st_mode) == 0o700
    assert {stat.S_IMODE(f.stat().st_mode) for f in chemin.parent.iterdir()} == {0o600}  # avec -wal et -shm
    base.fermer()


def test_droits_d_une_base_existante_corriges(tmp_path):
    chemin = tmp_path / "retro.sqlite"
    Base(chemin).fermer()
    chemin.chmod(0o644)
    Base(chemin).fermer()
    assert stat.S_IMODE(chemin.stat().st_mode) == 0o600


def test_base_creee_par_plusieurs_programmes_a_la_fois(tmp_path):
    # Avec Docker, le site et le collecteur démarrent ensemble
    with ThreadPoolExecutor(4) as fils:
        for essai in range(20):
            for creation in [fils.submit(creer, tmp_path / f"{essai}.sqlite") for _ in range(4)]:
                creation.result()
