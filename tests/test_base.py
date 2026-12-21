import stat

from retro.base import Base, Etat

ETAT = Etat(kilometrage=5689, latitude=47.2, longitude=-1.5, position_le="2026-12-09T08:00:00Z", autonomie=176, carburant=9)


def test_releve_identique_non_duplique(tmp_path):
    base = Base(tmp_path / "retro.sqlite")
    vid = base.vehicule("VF1TEST000000001", "Clio", "CL61VP", "GASLN", "t0")
    assert base.enregistrer(vid, ETAT, "t1") is True
    assert base.enregistrer(vid, ETAT, "t2") is False
    lignes = base.cnx.execute("SELECT horodatage, verifie_le FROM releves").fetchall()
    assert lignes == [("t1", "t2")]


def test_nouvel_etat_enregistre(tmp_path):
    base = Base(tmp_path / "retro.sqlite")
    vid = base.vehicule("VF1TEST000000001", "Clio", "CL61VP", "GASLN", "t0")
    base.enregistrer(vid, ETAT, "t1")
    autre = Etat(**{**ETAT.__dict__, "kilometrage": 5702, "latitude": 47.3})
    assert base.enregistrer(vid, autre, "t2") is True
    assert base.cnx.execute("SELECT count(*) FROM releves").fetchone()[0] == 2


def test_vehicule_unique_par_vin(tmp_path):
    base = Base(tmp_path / "retro.sqlite")
    assert base.vehicule("VF1A", "Clio", None, None, "t0") == base.vehicule("VF1A", "Clio VI", None, None, "t1")


def test_base_lisible_par_son_seul_proprietaire(tmp_path):
    chemin = tmp_path / "donnees" / "retro.sqlite"
    base = Base(chemin)
    base.vehicule("VF1ATEST000001234", "Clio", None, None, "2026-12-01T08:00:00+00:00")
    assert stat.S_IMODE(chemin.parent.stat().st_mode) == 0o700
    assert {stat.S_IMODE(f.stat().st_mode) for f in chemin.parent.iterdir()} == {0o600}  # avec -wal et -shm
    base.fermer()


def test_droits_d_une_base_existante_corriges(tmp_path):
    chemin = tmp_path / "retro.sqlite"
    Base(chemin).fermer()
    chemin.chmod(0o644)
    Base(chemin).fermer()
    assert stat.S_IMODE(chemin.stat().st_mode) == 0o600
