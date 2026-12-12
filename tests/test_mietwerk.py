import os
import tempfile

os.environ["MIETWERK_ORDNER"] = tempfile.mkdtemp()

from mietwerk import kasse, pool
from mietwerk.vast import Rechner, abbild, plaetze


def test_abbild_marke_wie_github():
    assert abbild().startswith("ghcr.io/chatterbotfreakogf/mietwerk:") and len(abbild().split(":")[1]) == 12


def test_plaetze_nach_kernen_und_grafikspeicher():
    assert plaetze(32, 12000) == 8 and plaetze(64, 8000) == 7 and plaetze(4, 8000) == 1


def test_platz_gilt_prozessweit_und_wird_frei():
    r = Rechner(1, "Test", 0.1, 8, 24000)  # 2 Plätze
    a, b = pool._platz_nehmen(r), pool._platz_nehmen(r)
    assert a and b and pool._platz_nehmen(r) is None and pool.belegt(1, 2)
    a.freigeben()
    b.freigeben()
    assert not pool.belegt(1, 2)


def test_kostenbuch_je_projekt():
    kasse.buchen("yt", "x", 0.01, 10)
    kasse.buchen("reel", "y", 0.02, 10)
    assert kasse.summe("yt") == 0.01 and kasse.summe() == 0.03


def test_tests_mieten_nie():
    import pytest

    from mietwerk.vast import MietFehler

    with pytest.raises(MietFehler):
        pool.rechner_besorgen(1, "test")


def test_voller_rechner_zaehlt_nicht():
    r = Rechner(2, "Test", 0.1, 4, 24000)  # 1 Platz
    p = pool._platz_nehmen(r)
    assert pool.voll(2, 1)
    p.freigeben()
    assert not pool.voll(2, 1)


def test_gemeinsamer_rechner_wird_nach_nutzung_geteilt():
    kasse.buchen("yt", "paket a", 0.01, 300, "X", 77)
    kasse.buchen("reel", "paket b", 0.01, 100, "X", 77)
    a = kasse._anteile("77", "reel")
    assert round(a["yt"], 2) == 0.75 and round(a["reel"], 2) == 0.25
    assert kasse._anteile("99", "reel") == {"reel": 1.0}
