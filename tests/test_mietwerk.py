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


def test_gesperrte_maschine_wird_nicht_mehr_angeboten():
    """15.12.: ein Rechner ohne Grafik-Treiber im Container rechnete WebGL auf dem Prozessor; seine Maschine wird gesperrt."""
    angebote = [{"id": 1, "machine_id": 77}, {"id": 2, "machine_id": 88}, {"id": 3}]
    assert len(pool.ohne_gesperrte(angebote)) == 3
    pool.sperren(77, "kein libEGL_nvidia")
    assert [o["id"] for o in pool.ohne_gesperrte(angebote)] == [2, 3]


class _Antwort:
    def __init__(self, code: int, out: bytes = b"", err: bytes = b""):
        self.returncode, self.stdout, self.stderr = code, out, err


def test_auftrag_bekommt_genug_grafikspeicher(monkeypatch):
    """Reels 15.12.: das Klangmodell braucht 16 GB; zweimal kam eine RTX 3060 mit 12 GB. Kleinere Rechner im Pool und kleinere
    Angebote kommen für so einen Auftrag nicht in Frage."""
    import pytest

    from mietwerk.vast import MietFehler

    monkeypatch.setenv("MIETWERK_IN_TESTS", "1")
    monkeypatch.setattr(pool, "_hausmeister_starten", lambda: None)
    monkeypatch.setattr(pool, "angebote", lambda **_: [{"id": 9, "machine_id": 1, "gpu_ram": 12288}])
    monkeypatch.setattr(Rechner, "ssh", lambda self, befehl, zeit, eingabe=None, still=False: _Antwort(0, b"bereit"))
    with pool._gesperrt() as z:
        z["rechner"] = {"11": {**Rechner(11, "RTX 3060", 0.1, 16, 12288).daten(), "status": "laeuft"},
                        "12": {**Rechner(12, "RTX 5060 Ti", 0.1, 16, 16311).daten(), "status": "laeuft"}}
    assert [r.id for r in pool.rechner_besorgen(1, "reel", melden=lambda s: None, gpu_ram_mb=15000)] == [12]
    assert [r.id for r in pool.rechner_besorgen(1, "reel", melden=lambda s: None)] == [11]  # ohne Wunsch wie bisher
    with pytest.raises(MietFehler, match="15000 MB Grafikspeicher"):  # der große ist ausgefallen, das einzige Angebot zu klein: nichts mieten
        pool.rechner_besorgen(1, "reel", melden=lambda s: None, gpu_ram_mb=15000, ohne={"12"})
    with pool._gesperrt() as z:
        z["rechner"] = {}


def test_ausgefallener_rechner_auftrag_laeuft_auf_anderem(monkeypatch, tmp_path):
    """Reels 15.12.: „Connection … closed by remote host“ mitten im Klang-Auftrag, der Auftrag war verloren. Jetzt: Rechner abgeben,
    einmal auf einem anderen; scheitert der Auftrag auf einem erreichbaren Rechner, wird nichts wiederholt."""
    import pytest

    from mietwerk import lauf
    from mietwerk.vast import MietFehler

    tot, gut = Rechner(21, "tot", 0.1, 8, 16000), Rechner(22, "gut", 0.1, 8, 16000)
    gefragt, abgegeben = [], []

    def ssh(self, befehl, zeit, eingabe=None, still=False):
        if self.id == 21:
            return _Antwort(255, b"", b"Connection closed by remote host")
        return _Antwort(0, b"bereit" if "echo bereit" in befehl else b"")

    def besorgen(anzahl, projekt, melden=print, gpu_ram_mb=0, ohne=None):
        gefragt.append((gpu_ram_mb, set(ohne or ())))
        return [gut if "21" in (ohne or ()) else tot]

    class Platz:
        def __init__(self, r):
            self.rechner, self.nr = r, 0

        def freigeben(self):
            pass

    monkeypatch.setattr(Rechner, "ssh", ssh)
    monkeypatch.setattr(Rechner, "abgleichen", lambda self, d: 0)
    monkeypatch.setattr(Rechner, "holen_datei", lambda self, pfad, ziel, zeit=0: ziel)
    monkeypatch.setattr(Rechner, "abgeben", lambda self: abgegeben.append(self.id))
    monkeypatch.setattr(pool, "rechner_besorgen", besorgen)
    monkeypatch.setattr(pool, "platz_warten", lambda rechner, halt: Platz(rechner[0]))
    monkeypatch.setattr(lauf.time, "sleep", lambda s: None)
    skript = tmp_path / "a.sh"
    skript.write_text("true")
    aus = lauf.ausfuehren("reel", skript, {}, ["/mw/reel/x.wav"], "bash a.sh", tmp_path, gpu_ram_mb=15000)
    assert list(aus) == ["/mw/reel/x.wav"] and abgegeben == [21] and gefragt == [(15000, set()), (15000, {"21"})]
    # erreichbar, aber der Befehl scheitert: kein zweiter Versuch
    monkeypatch.setattr(Rechner, "ssh", lambda self, befehl, zeit, eingabe=None, still=False: _Antwort(0, b"bereit") if "echo bereit" in befehl else _Antwort(1, b"", b"Fehler im Skript"))
    gefragt.clear()
    with pytest.raises(MietFehler, match="Fehler im Skript"):
        lauf.ausfuehren("reel", skript, {}, [], "bash a.sh", tmp_path)
    assert len(gefragt) == 1


def test_paket_laeuft_nach_ausfall_auf_anderem_rechner(monkeypatch):
    """Clips: fällt der Rechner unter einem Paket weg, kommt das Paket auf einen Ersatzrechner statt als Lücke zurück."""
    import json as _json

    from mietwerk import lauf

    tot, gut = Rechner(31, "tot", 0.1, 8, 16000), Rechner(32, "gut", 0.1, 8, 16000)

    def ssh(self, befehl, zeit, eingabe=None, still=False):
        if self.id == 31:
            return _Antwort(255, b"", b"Connection closed by remote host")
        return _Antwort(0, b"bereit")

    ersatz = []
    monkeypatch.setattr(Rechner, "ssh", ssh)
    monkeypatch.setattr(Rechner, "hoch", lambda self, d, zeit=0: None)
    monkeypatch.setattr(Rechner, "abgleichen", lambda self, d: 0)
    monkeypatch.setattr(Rechner, "abgeben", lambda self: None)
    monkeypatch.setattr(Rechner, "holen", lambda self, pfad, zeit=0: _json.dumps({"ergebnisse": [{"sek": 1.0, "rechner": self.id}]}).encode())
    monkeypatch.setattr(lauf.kasse, "pruefen", lambda usd: 1.0)
    monkeypatch.setattr(lauf.time, "sleep", lambda s: None)
    monkeypatch.setattr(pool, "rechner_besorgen", lambda anzahl, projekt, melden=print, gpu_ram_mb=0, ohne=None: (ersatz.append(set(ohne or ())), [gut])[1] if ohne else [tot])
    erg = list(lauf.stapel_viele("reel", lauf.ARBEITER, {}, [("clip", [{"a": 1}], 1.0)]))
    assert erg == [(0, [{"sek": 1.0, "rechner": 32}])] and ersatz == [{"31"}]


def _lokal(monkeypatch, r, abriss):
    """`ssh` läuft in einer Shell auf diesem Rechner; `abriss(nr, befehl)`: "vor" = kommt nie an, "nach" = läuft durch, Antwort geht verloren."""
    import subprocess

    from mietwerk import vast

    rufe = []

    def ssh(befehl, zeit, eingabe=None, still=False):
        rufe.append(befehl)
        art = abriss(len(rufe), befehl)
        if art == "vor":
            return _Antwort(255, b"", b"Connection reset by peer")
        res = subprocess.run(["sh", "-c", befehl], input=eingabe, capture_output=True, timeout=20)
        return _Antwort(255, b"", b"Connection reset by peer") if art == "nach" else res

    monkeypatch.setattr(r, "ssh", ssh)
    monkeypatch.setattr(vast.time, "sleep", lambda s: None)
    return rufe


def test_abriss_verwirft_kein_bezahltes_ergebnis(monkeypatch, tmp_path):
    """YouTube 20.12.: „Connection reset by peer“ kostete 33 von 166 Szenen, obwohl die Rechner weiterrechneten."""
    for art, laeufe in (("nach", 1), ("vor", 1)):
        z = tmp_path / f"zaehler_{art}"
        r = Rechner(41, "r", 0.1, 8, 16000)
        _lokal(monkeypatch, r, lambda nr, b, art=art: art if nr == 1 else None)
        assert r.auftrag(f"echo x >> {z}", str(tmp_path / "ende"), 60).returncode == 0
        assert z.read_text().count("x") == laeufe  # genau einmal gerechnet
    # ein echter Fehler des Auftrags bleibt ein Fehler, auch wenn die Antwort verloren ging
    r = Rechner(42, "r", 0.1, 8, 16000)
    _lokal(monkeypatch, r, lambda nr, b: "nach" if nr == 1 else None)
    assert r.auftrag("exit 3", str(tmp_path / "ende"), 60).returncode == 3
    # eine liegen gebliebene Marke gilt nie für den nächsten Auftrag
    (tmp_path / "ende").write_text("0")
    r = Rechner(43, "r", 0.1, 8, 16000)
    _lokal(monkeypatch, r, lambda nr, b: None)
    assert r.auftrag("exit 4", str(tmp_path / "ende"), 60).returncode == 4


def test_holen_nach_abriss_und_dauerhaft_weg(monkeypatch, tmp_path):
    import pytest

    from mietwerk.vast import ABRISS_PAUSEN_S, MietFehler

    q = tmp_path / "aus.json"
    q.write_bytes(b"inhalt")
    r = Rechner(44, "r", 0.1, 8, 16000)
    _lokal(monkeypatch, r, lambda nr, b: "vor" if nr <= 2 else None)
    assert r.holen(str(q)) == b"inhalt"
    rufe = _lokal(monkeypatch, r, lambda nr, b: "vor")
    with pytest.raises(MietFehler):
        r.holen(str(q))
    assert len(rufe) == len(ABRISS_PAUSEN_S) + 1


def test_grosse_datei_laedt_nach_abriss_weiter(monkeypatch, tmp_path):
    from mietwerk import vast

    q, marke = tmp_path / "film.mp4", tmp_path / "erster"
    q.write_bytes(bytes(range(256)) * 400)
    r = Rechner(45, "r", 0.1, 8, 16000)
    # beim ersten Mal kommen nur 5000 Bytes, dann reißt die Verbindung
    skript = tmp_path / "ssh.sh"
    skript.write_text(f'if [ ! -f {marke} ]; then touch {marke}; sh -c "$1" | head -c 5000; exit 255; fi; sh -c "$1"')
    monkeypatch.setattr(r, "_cmd", lambda: ["sh", str(skript)])
    monkeypatch.setattr(vast.time, "sleep", lambda s: None)
    assert r.holen_datei(str(q), tmp_path / "ziel.mp4").read_bytes() == q.read_bytes()


def test_abgerissenes_hochladen_verstuemmelt_nichts(monkeypatch, tmp_path):
    """YouTube 20.12. (q062): der Rest eines abgerissenen Versuchs lief auf dem Rechner weiter und schrieb die halbe Datei."""
    import os
    import subprocess

    from mietwerk import vast

    ziel, inhalt = tmp_path / "ein.pkl", os.urandom(300_000)
    r, nr = Rechner(46, "r", 0.1, 8, 16000), []

    def ssh(befehl, zeit, eingabe=None, still=False):
        befehl = befehl.replace("-C /", f"-C {tmp_path}")
        nr.append(1)
        if len(nr) == 1:  # zuerst kommt alles an, aber die Antwort reißt ab
            subprocess.run(["sh", "-c", befehl], input=eingabe, capture_output=True, timeout=20)
            return _Antwort(255, b"", b"Connection reset by peer")
        res = subprocess.run(["sh", "-c", befehl], input=eingabe, capture_output=True, timeout=20)
        subprocess.run(["sh", "-c", befehl], input=eingabe[: len(eingabe) // 2], capture_output=True, timeout=20)  # der Nachzügler mit halben Daten
        return res

    monkeypatch.setattr(r, "ssh", ssh)
    monkeypatch.setattr(vast.time, "sleep", lambda s: None)
    r.hoch({"/ein.pkl": inhalt})
    assert ziel.read_bytes() == inhalt and len(nr) == 2


def test_unterbrechbar_gebot_und_wahl_nach_leistung(monkeypatch):
    """21.12.2026 (ZS709): Gebot statt Festpreis, Wahl nach Preis je gemessener Leistung (nicht je Kern)."""
    from mietwerk import vast

    # Wie die Schnittstelle antwortet (geprüft 21.12.2026): `dph_total` ist in der Gebots-Suche Mindestgebot + Platte, nicht der Festpreis
    roh = [
        {"id": 1, "gpu_name": "RTX 3080", "dph_total": 0.111, "min_bid": 0.10, "cpu_cores_effective": 16, "gpu_ram": 10240, "geolocation": "Spain, ES"},
        {"id": 2, "gpu_name": "RTX 5060 Ti", "dph_total": 0.131, "min_bid": 0.12, "cpu_cores_effective": 16, "gpu_ram": 16384, "geolocation": "Poland, PL"},
        {"id": 3, "gpu_name": "RTX 4090", "dph_total": 0.511, "min_bid": 0.50, "cpu_cores_effective": 16, "gpu_ram": 24576, "geolocation": "France, FR"},
    ]
    monkeypatch.setattr(vast, "api", lambda *a, **k: {"offers": [dict(o) for o in roh]})
    monkeypatch.setattr(vast, "UNTERBRECHBAR", True)
    monkeypatch.setattr(vast, "GEBOT_AUFSCHLAG", 1.25)
    aus = vast.angebote()
    assert [o["id"] for o in aus] == [2, 1]  # 4090: Gebot 0,625 über dem Höchstpreis; 5060 Ti schneller je Dollar als 3080
    assert aus[0]["gebot"] == 0.15 and aus[0]["preis"] == 0.161  # bezahlt wird Gebot + Platte

    gesendet = {}
    monkeypatch.setattr(vast, "abbild", lambda: "bild")
    monkeypatch.setattr(vast, "api", lambda art, pfad, daten=None: gesendet.update(daten or {}) or {"success": True, "new_contract": 7})
    vast.Rechner.mieten(aus[0], "marke", "ssh-ed25519 x")
    assert gesendet["price"] == 0.15  # ohne `price` mietet Vast zum Festpreis (rund das 2,5-fache)


# ---------------------------------------------------------------- Sparhebel 21.12.2026: gemeinsame Obergrenze (Reels, mit YouTube abgestimmt)
def _grenze(monkeypatch, gesamt, je_projekt=0):
    monkeypatch.setenv("MIETWERK_IN_TESTS", "1")
    monkeypatch.setattr(pool, "_hausmeister_starten", lambda: None)
    monkeypatch.setattr(pool, "GESAMT", gesamt)
    monkeypatch.setattr(pool, "JE_PROJEKT", je_projekt)
    monkeypatch.setattr(pool, "GRENZE_TAKT_S", 0)
    monkeypatch.setattr(pool, "ssh_schluessel", lambda: "schluessel")
    with pool._gesperrt() as z:
        z["rechner"], z["reserviert"] = {}, {}


def test_obergrenze_mietet_nicht_ueber_gesamt(monkeypatch):
    """20 Prozesse zugleich dürfen zusammen nicht mehr als GESAMT Rechner halten: sind alle belegt, wird nicht gemietet, sondern auf
    einen Platz der laufenden gewartet."""
    _grenze(monkeypatch, 2)
    monkeypatch.setattr(pool, "voll", lambda rid, plaetze: True)
    monkeypatch.setattr(pool, "angebote", lambda **_: [{"id": 9, "machine_id": 1, "gpu_ram": 16000}])
    monkeypatch.setattr(Rechner, "mieten", classmethod(lambda cls, o, marke, pub: (_ for _ in ()).throw(AssertionError("darf nicht mieten"))))
    monkeypatch.setattr(Rechner, "ssh", lambda self, befehl, zeit, eingabe=None, still=False: _Antwort(0, b"bereit"))
    with pool._gesperrt() as z:
        z["rechner"] = {"1": {**Rechner(1, "a", 0.1, 16, 16000).daten(), "status": "laeuft", "projekt": "youtube"},
                        "2": {**Rechner(2, "b", 0.1, 16, 16000).daten(), "status": "laeuft", "projekt": "reel"}}
    assert [r.id for r in pool.rechner_besorgen(1, "reel", melden=lambda s: None)] == [1]  # voll, aber da: platz_warten wartet
    with pool._gesperrt() as z:
        assert z["reserviert"] == {}


def test_obergrenze_je_projekt_und_reservierung(monkeypatch):
    """Die Projekt-Grenze lässt dem anderen Projekt Platz; eine Reservierung zählt mit, bis sie eingelöst oder verfallen ist."""
    _grenze(monkeypatch, 3, je_projekt=1)
    with pool._gesperrt() as z:
        z["rechner"] = {"1": {**Rechner(1, "a", 0.1, 16, 16000).daten(), "status": "laeuft", "projekt": "reel"}}
    assert pool._reservieren("reel") is None  # reel hat seine 1
    k = pool._reservieren("youtube")
    assert k and pool._reservieren("youtube") is None  # youtube hat jetzt 1 (reserviert)
    pool._reservierung_weg(k)
    assert pool._reservieren("youtube")


def test_verwaiste_reservierung_verfaellt(monkeypatch):
    _grenze(monkeypatch, 1)
    with pool._gesperrt() as z:
        z["reserviert"] = {"res-alt": {"projekt": "reel", "t": 0.0}}  # Absturz beim Mieten vor langer Zeit
    assert pool._reservieren("reel")


def test_abgelehnter_rechner_gibt_reservierung_frei(monkeypatch):
    """Bitte der YouTube-Sitzung 21.12.: scheitert das Mieten oder die Prüfung danach (Grafik, Startpaket), ist die Reservierung sofort
    frei und blockiert nicht 15 Minuten."""
    import pytest

    from mietwerk.vast import MietFehler

    _grenze(monkeypatch, 1)
    monkeypatch.setattr(pool, "angebote", lambda **_: [{"id": 9, "machine_id": 1, "gpu_ram": 16000}, {"id": 10, "machine_id": 2, "gpu_ram": 16000}])

    def mieten(cls, o, marke, pub):
        if o["id"] == 9:
            raise MietFehler("abgelehnt")
        return Rechner(31, "neu", 0.1, 16, 16000)

    monkeypatch.setattr(Rechner, "mieten", classmethod(mieten))
    monkeypatch.setattr(Rechner, "warten", lambda self, frist=0: None)
    monkeypatch.setattr(Rechner, "abgeben", lambda self: None)
    monkeypatch.setattr(Rechner, "ssh", lambda self, befehl, zeit, eingabe=None, still=False: _Antwort(1))  # Startpaket fehlt
    with pytest.raises(MietFehler, match="Kein Rechner bereit"):
        pool.rechner_besorgen(1, "reel", melden=lambda s: None)
    with pool._gesperrt() as z:
        assert z["reserviert"] == {} and z["rechner"] == {}
    assert pool._reservieren("reel")  # die Grenze ist wieder frei


def test_grenze_wartet_mit_meldung(monkeypatch):
    """Bitte der YouTube-Sitzung 21.12.: beim Warten steht im Protokoll, warum und wer die Plätze hält."""
    import pytest

    from mietwerk.vast import MietFehler

    _grenze(monkeypatch, 2)
    monkeypatch.setattr(pool, "GRENZE_WARTEN_S", 0)
    with pool._gesperrt() as z:
        z["reserviert"] = {"r1": {"projekt": "youtube", "t": 9e18}, "r2": {"projekt": "reel", "t": 9e18}}
    meldungen = []
    with pytest.raises(MietFehler, match="Obergrenze"):
        pool.rechner_besorgen(1, "reel", melden=meldungen.append)
    assert any("Grenze 2 erreicht, warte auf Platz (2/2, davon reel 1, youtube 1)" in m for m in meldungen), meldungen
    with pool._gesperrt() as z:
        z["reserviert"] = {}
