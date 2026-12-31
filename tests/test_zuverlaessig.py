"""Mietrechner zuverlässig (YouTube ZS836, 23.12.2026): abgelehnt, aber angelegt · langsame Leitung · Festpreis · Übertragung fortsetzen."""

import os
import tempfile
import threading
import time

os.environ.setdefault("MIETWERK_ORDNER", tempfile.mkdtemp())

import pytest

from mietwerk import hausmeister, pool, vast
from mietwerk.vast import MietFehler, Rechner


class _A:
    def __init__(self, code: int = 0, out: bytes = b"", err: bytes = b""):
        self.returncode, self.stdout, self.stderr = code, out, err


@pytest.fixture
def miete(monkeypatch):
    monkeypatch.setenv("MIETWERK_IN_TESTS", "1")
    monkeypatch.setattr(pool, "_hausmeister_starten", lambda: None)
    monkeypatch.setattr(pool, "ssh_schluessel", lambda: "k")
    monkeypatch.setattr(pool.kasse, "buchen", lambda *a, **k: None)
    pool.GESPERRT.unlink(missing_ok=True)
    with pool._gesperrt() as z:
        z["rechner"], z["reserviert"] = {}, {}
    yield monkeypatch
    pool.GESPERRT.unlink(missing_ok=True)
    with pool._gesperrt() as z:
        z["rechner"], z["reserviert"] = {}, {}


ANGEBOTE = [{"id": n, "machine_id": 100 + n, "gpu_ram": 16000, "gpu_name": "RTX", "cpu_cores_effective": 16, "geolocation": "PL", "preis": 0.1} for n in (1, 2, 3)]


def _vast(monkeypatch, da: dict):
    """Vast nachgestellt: Angebot 1 meldet „abgelehnt“, legt aber trotzdem einen Rechner an."""
    weg = []

    def api(methode, pfad, daten=None, oeffentlich=False):
        if pfad.startswith("/asks/"):
            nr = int(pfad.split("/")[2])
            da[500 + nr] = {"id": 500 + nr, "label": daten["label"], "start_date": time.time()}
            return {"success": False, "msg": "no_such_ask"} if nr == 1 else {"success": True, "new_contract": 500 + nr}
        if methode == "DELETE":
            nr = int(pfad.split("/")[2])
            weg.append(nr)
            da.pop(nr)
            return {}
        return {"instances": list(da.values())}

    monkeypatch.setattr(vast, "api", api)
    monkeypatch.setattr(vast, "abbild", lambda: "bild")
    monkeypatch.setattr(pool, "angebote", lambda **_: [dict(o) for o in ANGEBOTE])
    monkeypatch.setattr(Rechner, "warten", lambda self, frist=0: None)
    monkeypatch.setattr(Rechner, "ssh", lambda self, befehl, zeit, eingabe=None, still=False: _A(0, b"bereit grafik-ok"))
    return weg


def test_abgelehnt_aber_angelegt_wird_sofort_abgegeben(miete):
    da = {7: {"id": 7, "label": "fremdes-projekt", "start_date": 0}, 8: {"id": 8, "label": "mietwerk-reel-1", "start_date": time.time()}}
    weg = _vast(miete, da)
    miete.setattr(pool, "leitung_und_last", lambda r: (5.0, 0.3))
    meldungen = []
    assert [r.id for r in pool.rechner_besorgen(1, "yt", melden=meldungen.append)] == [502]
    assert weg == [501] and set(da) == {7, 8, 502}  # nur der eigene aus genau dieser Miete, nie ein anderer Lauf, nie ein fremder
    assert any("abgelehnt gemeldet" in m for m in meldungen)


def test_hausmeister_gibt_verwaiste_ab_und_wartet_auf_junge(miete):
    alt, jung = time.time() - 7200, time.time() - 30
    da = {7: {"id": 7, "label": "fremdes-projekt", "start_date": alt}, 11: {"id": 11, "label": "mietwerk-yt-1", "start_date": alt},
          12: {"id": 12, "label": "mietwerk-reel-2", "start_date": jung}, 13: {"id": 13, "label": "mietwerk-reel-3", "start_date": alt}}
    weg = _vast(miete, da)
    miete.setattr(Rechner, "status", lambda self: {"actual_status": "running"})
    with pool._gesperrt() as z:
        z["rechner"] = {"13": {**Rechner(13, "a", 0.1, 16, 16000).daten(), "status": "laeuft", "t_letzt": time.time()}}
    assert hausmeister.runde() == 2  # einer im Pool, ein junger, der vielleicht gerade gemietet wird
    assert weg == [11] and set(da) == {7, 12, 13}


def test_hausmeister_laesst_gemietete_in_ruhe_solange_der_lauf_weitere_besorgt(miete):
    alt = time.time() - 3600
    da = {n: {"id": n, "label": f"mietwerk-yt-{n}", "start_date": alt} for n in (21, 22, 23)}
    weg = _vast(miete, da)
    miete.setattr(Rechner, "status", lambda self: {"actual_status": "running"})
    grund = {**Rechner(0, "a", 0.1, 16, 16000).daten(), "t_letzt": alt, "t_start": alt}
    with pool._gesperrt() as z:
        z["rechner"] = {"21": {**grund, "id": 21, "status": "laeuft", "haelt": os.getpid()},  # der Lauf mietet noch
                        "22": {**grund, "id": 22, "status": "laeuft", "haelt": 99999999}, "23": {**grund, "id": 23, "status": "startet", "haelt": 99999999}}
    assert hausmeister.runde() == 1 and sorted(weg) == [22, 23]
    pool._loslassen()
    assert "haelt" not in pool.zustand()["rechner"]["21"] and time.time() - pool.zustand()["rechner"]["21"]["t_letzt"] < 5


def test_hausmeister_endet_nicht_ohne_auskunft(miete):
    miete.setattr(vast, "api", lambda *a, **k: (_ for _ in ()).throw(MietFehler("keine Verbindung")))
    assert hausmeister.runde() == 1


def test_langsamer_und_ueberlasteter_rechner_wird_verworfen(miete):
    da = {}
    weg = _vast(miete, da)
    miete.setattr(pool, "angebote", lambda **_: [dict(o) for o in ANGEBOTE[1:]] + [{**ANGEBOTE[0], "id": 4, "machine_id": 104}])
    messung = {502: (0.05, 0.2), 503: (5.0, 37.0), 504: (5.2, 0.4)}  # 50 KB/s · Last wie am 23.12. · gut
    miete.setattr(pool, "leitung_und_last", lambda r: messung[r.id])
    assert [r.id for r in pool.rechner_besorgen(1, "yt", melden=lambda s: None)] == [504]
    assert weg == [502, 503] and set(pool.gesperrte()) == {"102", "103"}
    miete.setattr(pool.time, "time", lambda t=time.time(): t + 25 * 3600)  # befristet: nach einem Tag wieder im Angebot
    assert pool.gesperrte() == {}


def test_eigene_langsame_leitung_verwirft_nicht_alle(miete):
    weg = _vast(miete, {})
    miete.setattr(pool, "angebote", lambda **_: [dict(o) for o in ANGEBOTE[1:]])
    miete.setattr(pool, "leitung_und_last", lambda r: (0.3, 0.2))
    meldungen = []
    assert [r.id for r in pool.rechner_besorgen(1, "yt", melden=meldungen.append)] == [503]
    assert weg == [502] and any("eigene Leitung" in m for m in meldungen)


def test_festpreis_nimmt_keinen_gebotsrechner(miete):
    gefragt = []
    _vast(miete, {})
    miete.setattr(pool, "angebote", lambda **k: gefragt.append(k) or [dict(ANGEBOTE[1])])
    miete.setattr(pool, "leitung_und_last", lambda r: (5.0, 0.3))
    with pool._gesperrt() as z:
        z["rechner"] = {"21": {**Rechner(21, "gebot", 0.1, 16, 16000).daten(), "status": "laeuft"}}
    assert [r.id for r in pool.rechner_besorgen(1, "yt", melden=lambda s: None)] == [21]  # Bilder: wie bisher
    neu = pool.rechner_besorgen(1, "yt", melden=lambda s: None, festpreis=True)
    assert [r.id for r in neu] == [502] and neu[0].fest and gefragt == [{"festpreis": True}]
    assert [r.id for r in pool.rechner_besorgen(1, "yt", melden=lambda s: None, festpreis=True)] == [502]  # 4K findet den Rechner des Schnitts wieder


def test_festpreis_fragt_ohne_gebot(monkeypatch):
    fragen = []
    monkeypatch.setattr(vast, "UNTERBRECHBAR", True)
    roh = {"id": 1, "gpu_name": "RTX 3080", "dph_total": 0.2, "min_bid": 0.1, "cpu_cores_effective": 16, "gpu_ram": 10240, "geolocation": "Spain, ES"}
    monkeypatch.setattr(vast, "api", lambda m, p, q=None, **k: fragen.append(q) or {"offers": [dict(roh)]})
    assert "gebot" not in vast.angebote(festpreis=True)[0] and "gebot" in vast.angebote()[0]
    assert [q["type"] for q in fragen] == ["on-demand", "bid"]


def _abriss(tmp_path, monkeypatch, r, stueck: int):
    """Die Leitung reißt bei jedem Versuch nach `stueck` Bytes ab."""
    s = tmp_path / "ssh.sh"
    s.write_text(f'case "$1" in dd*) head -c {stueck} | sh -c "$1"; exit 255;; tail*) sh -c "$1" | head -c {stueck}; exit 255;; *) sh -c "$1";; esac')
    monkeypatch.setattr(r, "_cmd", lambda: ["sh", str(s)])
    monkeypatch.setattr(vast.time, "sleep", lambda t: None)


def test_grosse_datei_hoch_und_runter_trotz_vieler_abrisse(monkeypatch, tmp_path):
    q, fern = tmp_path / "final.mp4", tmp_path / "fern" / "final.mp4"
    q.write_bytes(os.urandom(12_345_678))
    r = Rechner(60, "r", 0.1, 8, 16000)
    _abriss(tmp_path, monkeypatch, r, 1_500_000)  # neun Abrisse, mehr als die vier Versuche von früher
    monkeypatch.setattr(vast, "PAKET_B", 1_000_000)
    assert r.abgleichen({str(fern): q}) == q.stat().st_size
    assert fern.read_bytes() == q.read_bytes()
    assert r.holen_datei(str(fern), tmp_path / "zurueck.mp4").read_bytes() == q.read_bytes()
    assert not list(tmp_path.rglob("*.teil*"))


def test_holen_setzt_ueber_zwei_aufrufe_fort_und_mischt_keine_fassungen(monkeypatch, tmp_path):
    fern, ziel = tmp_path / "film.mp4", tmp_path / "ziel.mp4"
    fern.write_bytes(b"A" * 5000)
    r = Rechner(61, "r", 0.1, 8, 16000)
    _abriss(tmp_path, monkeypatch, r, 0)
    with pytest.raises(MietFehler, match="gescheitert"):
        r.holen_datei(str(fern), ziel)
    ziel.with_suffix(".mp4.teil").write_bytes(b"A" * 3000)
    rufe = []
    echt = vast.subprocess.run
    monkeypatch.setattr(r, "_cmd", lambda: ["sh", "-c"])
    monkeypatch.setattr(vast.subprocess, "run", lambda c, **k: rufe.append(c[-1]) or echt(c, **k))
    assert r.holen_datei(str(fern), ziel).read_bytes() == b"A" * 5000 and any("+3001" in b for b in rufe)
    ziel.with_suffix(".mp4.teil").write_bytes(b"A" * 3000)
    ziel.with_suffix(".mp4.teil.txt").write_text(f"{fern} 5000 1")  # auf dem Rechner liegt inzwischen eine neue Fassung
    fern.write_bytes(b"B" * 5000)
    assert r.holen_datei(str(fern), ziel).read_bytes() == b"B" * 5000


class _Welt:
    """Nachgestellte Rechner mit 2 Plätzen; `stirbt[id] = n`: nach n Paketen nicht mehr erreichbar (Bethke, 23.12.: „Connection refused“)."""

    def __init__(self, monkeypatch, stirbt: dict[int, int], ersatz: list[int], hoch_s: float = 0.0):
        from mietwerk import lauf

        self.lauf, self.stirbt, self.gerechnet, self.gemietet = lauf, stirbt, {}, []
        self.hoch_s, self.sperre = hoch_s, threading.Lock()
        monkeypatch.setattr(lauf.kasse, "pruefen", lambda s: 9.0)
        monkeypatch.setattr(lauf.kasse, "buchen", lambda *a, **k: None)
        monkeypatch.setattr(lauf, "ERSATZ_PAUSEN_S", (0, 0))
        monkeypatch.setattr(lauf, "_erreichbar", lambda r, mal=3: not self.tot(r))
        monkeypatch.setattr(lauf.pool, "ausgefallen", lambda r, grund, melden=print: None)

        def besorgen(anzahl, projekt, melden=print, ohne=None, **k):
            if not ersatz:
                raise MietFehler("Kein Rechner bereit")
            self.gemietet.append(ersatz[0])
            return [Rechner(ersatz.pop(0), "t", 0.1, 8, 24000)]

        monkeypatch.setattr(lauf.pool, "rechner_besorgen", besorgen)
        monkeypatch.setattr(Rechner, "abgleichen", lambda r, d: self.abgleichen(r, d))
        monkeypatch.setattr(Rechner, "hoch", lambda r, d: None)
        monkeypatch.setattr(Rechner, "auftrag", lambda r, *a: self.auftrag(r, *a))
        monkeypatch.setattr(Rechner, "holen", lambda r, p: b'{"ergebnisse": [{"ok": 1}]}')

    def tot(self, r) -> bool:
        return self.gerechnet.get(r.id, 0) >= self.stirbt.get(r.id, 10**9)

    def abgleichen(self, r, dateien) -> int:
        if self.tot(r):
            raise MietFehler("Hochladen gescheitert: Connection refused")
        return 0

    def auftrag(self, r, befehl, marke, zeit):
        time.sleep(0.05)
        with self.sperre:
            if self.tot(r):
                raise MietFehler("Connection refused")
            self.gerechnet[r.id] = self.gerechnet.get(r.id, 0) + 1
        return _A(0)

    def laufen(self, n: int) -> list[bool]:
        aus: list = [None] * n

        def los():
            for nr, erg in self.lauf.stapel_viele("yt", self.lauf.ARBEITER, {}, [(f"p{i}", [{"a": i}], 1.0) for i in range(n)], festpreis=True):
                aus[nr] = erg[0].get("ok") == 1

        t = threading.Thread(target=los, daemon=True)
        t.start()
        t.join(30)
        assert not t.is_alive(), "der Lauf hängt"
        return aus


def test_ausfall_ganz_am_ende_wird_nachgerechnet(monkeypatch):
    """Die letzten Pakete fallen mit ihrem Rechner aus, wenn keine offenen mehr warten: vorher war dann kein Arbeiter mehr da."""
    w = _Welt(monkeypatch, {31: 5, 32: 0, 33: 1}, [31, 32, 33, 34])
    assert w.laufen(12) == [True] * 12 and w.gemietet == [31, 32, 33, 34]


def test_kein_ersatz_endet_mit_meldung_statt_zu_haengen(monkeypatch, capsys):
    aus = _Welt(monkeypatch, {41: 3}, [41]).laufen(10)
    assert aus.count(True) == 3 and aus.count(False) == 7 and "kein Ersatzrechner" in capsys.readouterr().out


def test_hochladen_auf_einen_rechner_haelt_die_anderen_nicht_auf(monkeypatch):
    from mietwerk import lauf

    frei, laedt = threading.Event(), threading.Event()

    def abgleichen(r, d):
        if r.id == 51:
            laedt.set()
            frei.wait(10)
        return 0

    monkeypatch.setattr(Rechner, "abgleichen", abgleichen)
    a, b = Rechner(51, "a", 0.1, 8, 24000), Rechner(52, "b", 0.1, 8, 24000)
    fertig, sperren, sperre = set(), {}, threading.Lock()
    t = threading.Thread(target=lauf._vorbereiten, args=(a, "yt", lauf.ARBEITER, {}, fertig, sperren, sperre))
    t.start()
    assert laedt.wait(5) and sperre.acquire(timeout=1)  # die gemeinsame Sperre ist frei, fertige Pakete werden abgelegt
    sperre.release()
    lauf._vorbereiten(b, "yt", lauf.ARBEITER, {}, fertig, sperren, sperre)
    assert (52, "yt") in fertig and (51, "yt") not in fertig
    frei.set()
    t.join(5)


def test_angehaltener_rechner_wird_sofort_aufgegeben(monkeypatch):
    uhr = [0.0]
    monkeypatch.setattr(vast.time, "time", lambda: uhr[0])
    monkeypatch.setattr(vast.time, "sleep", lambda s: uhr.__setitem__(0, uhr[0] + s))
    monkeypatch.setattr(Rechner, "status", lambda self: {"actual_status": "exited", "intended_status": "stopped"})
    with pytest.raises(MietFehler, match="angehalten"):
        Rechner(1, "r", 0.1, 8, 16000).warten(600)
    assert uhr[0] < 60


# ---------------------------------------------------------------- Totmannschalter (YouTube ZS907, 31.12.2026)
def test_jede_miete_bringt_den_totmannschalter_mit(miete):
    fragen = []
    miete.setattr(vast, "api", lambda m, p, q=None, **k: fragen.append(q) or {"success": True, "new_contract": 77})
    miete.setattr(vast, "abbild", lambda: "bild")
    Rechner.mieten({"id": 1, "gpu_name": "RTX", "cpu_cores_effective": 16, "gpu_ram": 16000, "preis": 0.1}, "mietwerk-yt-1", "ssh-ed25519 AAAA k")
    start = fragen[0]["onstart"]
    assert f"touch {vast.HERZ}" in start and ".mw_totmann.py" in start and "authorized_keys" in start
    assert len(start) < 3500  # Vast kürzt lange Startzeilen
    code = vast._TOTMANN.replace("@FRIST@", str(vast.TOTMANN_S)).replace("@HERZ@", vast.HERZ).replace("@API@", vast.API)
    compile(code, "totmann", "exec")
    assert "@" not in vast.totmann(120).split("base64")[0] and '"DELETE"' in code and "CONTAINER_API_KEY" in code


def test_hausmeister_sendet_herzschlag_nur_an_laufende_mit_adresse(miete):
    _vast(miete, {})
    rufe = []
    miete.setattr(Rechner, "status", lambda self: {"actual_status": "running"})
    miete.setattr(Rechner, "ssh", lambda self, befehl, zeit, eingabe=None, still=False: rufe.append((self.id, befehl)) or _A(0))
    grund = {**Rechner(0, "a", 0.1, 16, 16000).daten(), "t_letzt": time.time(), "t_start": time.time(), "haelt": os.getpid()}
    with pool._gesperrt() as z:
        z["rechner"] = {"31": {**grund, "id": 31, "status": "laeuft", "host": "1.2.3.4", "port": 22},
                        "32": {**grund, "id": 32, "status": "startet"},  # noch ohne Adresse: sein Startskript hat die Datei eben angelegt
                        "33": {**grund, "id": 33, "status": "gestoppt", "host": "1.2.3.5", "port": 22}}  # fmt: skip
    hausmeister.runde()
    assert [r for r in rufe if "mw_herz" in r[1]] == [(31, f"touch {vast.HERZ}")]


def test_fremdes_programm_unter_alter_nummer_ist_kein_hausmeister():
    assert not pool._ist_hausmeister(os.getpid()) and not pool._ist_hausmeister(99999999)


def test_auftrag_uebersteht_abriss_ohne_die_ausgabe_zu_verlieren(monkeypatch, tmp_path):
    """31.12.2026 (YouTube, zwei Feinprüfungen): Die Verbindung riss während der Arbeit, der Rechner rechnete zu Ende, aber die letzte
    Ausgabezeile ging in die tote Leitung, das Programm endete deshalb mit Fehler und der fertige, bezahlte Auftrag galt als gescheitert."""
    s = tmp_path / "ssh.sh"  # der erste lange Befehl verliert sofort seine Leitung (Ausgabe geschlossen), danach steht sie wieder
    s.write_text(f'if [ ! -f {tmp_path}/riss ]; then touch {tmp_path}/riss; sh -c "$1" | head -c 0; exit 255; fi; sh -c "$1"')
    r = Rechner(62, "r", 0.1, 8, 16000)
    monkeypatch.setattr(r, "_cmd", lambda: ["sh", str(s)])
    monkeypatch.setattr(vast.time, "sleep", lambda t: None)
    arbeit = f"python3 -c \"import time; time.sleep(0.4); open('{tmp_path}/ergebnis', 'w').write('da'); print('fertig: 3 Bögen', flush=True)\""
    res = r.auftrag(arbeit, str(tmp_path / "ende"), 60)
    assert (tmp_path / "ergebnis").read_text() == "da"
    assert res.returncode == 0 and b"fertig: 3 B" in res.stdout
    assert not [p.name for p in tmp_path.iterdir() if p.name.startswith("ende")]  # Marke und Ausgabe aufgeräumt
    fehl = r.auftrag("echo kaputt >&2; exit 3", str(tmp_path / "ende"), 60)
    assert fehl.returncode == 3 and b"kaputt" in fehl.stdout + fehl.stderr
