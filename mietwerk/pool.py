"""Gemeinsamer warmer Rechner (Pool) für YouTube und Reels.

Zustand in `~/.mietwerk/pool.json` (Sperre `pool.lock`). Wer rendert, nimmt freie Plätze (je Platz eine Sperrdatei, `flock`):
die Plätze gehören keinem Projekt, beide rendern auf demselben Rechner. Der Hausmeister (`python -m mietwerk.hausmeister`, startet
von selbst) gibt einen Rechner nach `LEERLAUF_S` ohne Arbeit ganz ab (Nutzer 13.12., ZS266: „es soll machen und dann sofort beenden
oder nur 5 min halten“; vorher 30 Min. warm, dann gestoppt und erst nach 24 h abgegeben). Ein neuer Rechner ist in rund 90 s bereit.
Wird ein gestoppter Rechner gebraucht und startet er nicht binnen `WECKFRIST_S` (bei Vast kann er inzwischen vergeben sein),
wird er abgegeben und neu gemietet (Reels-Sitzung, 13.12.)."""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

from . import kasse
from .vast import MietFehler, Rechner, angebote, ssh_schluessel

ORDNER = Path(os.environ.get("MIETWERK_ORDNER", Path.home() / ".mietwerk"))
MARKE = "mietwerk"  # Etikett auf Vast: nur solche Rechner gibt die Notbremse ab (alte: yt-render, reel-render)
LEERLAUF_S = int(os.environ.get("MIETWERK_LEERLAUF_S", "300"))  # ZS266: 5 Min. statt 30
GESTOPPT_S = 0  # ZS266: gestoppte Rechner (aus älteren Ständen) sofort abgeben, die Platte kostet sonst weiter
WECKFRIST_S = 60
HOECHSTENS = int(os.environ.get("MIETWERK_RECHNER_MAX", "4"))
# Sparhebel 21.12.2026 (Reels mit Zustimmung der YouTube-Sitzung): HOECHSTENS gilt je Aufruf; 20 Prozesse zugleich könnten so 20 × 4
# Rechner mieten. Die gemeinsame Obergrenze zählt unter der Pool-Sperre alle laufenden, startenden und reservierten Rechner aller
# Prozesse; vor jedem Mieten wird ein Platz reserviert (`pool.json` → "reserviert"), damit gleichzeitige Prozesse nicht beide mieten.
GESAMT = int(os.environ.get("MIETWERK_RECHNER_GESAMT", "8"))  # über alle Prozesse und Projekte
JE_PROJEKT = int(os.environ.get("MIETWERK_RECHNER_PROJEKT", "0"))  # je Projekt (0 = wie GESAMT)
RESERVIERUNG_S = 900  # eine Reservierung ohne Abschluss (Absturz beim Mieten) verfällt danach
GRENZE_WARTEN_S = int(os.environ.get("MIETWERK_GRENZE_WARTEN_S", "1800"))  # so lange auf einen freien Rechner warten, wenn die Grenze voll ist
GRENZE_TAKT_S = 15
# 15.12.2026 (YouTube, ZS517): ein Rechner (RTX 4060 Ti, HU) hatte die Grafikkarte, aber keinen Grafik-Treiber im Container
# (kein `libEGL_nvidia`, nur Mesa): Chrome rechnete WebGL auf dem Prozessor (llvmpipe), Szenen brauchten bis 940 s und liefen in
# Zeitüberschreitungen. Seither wird nach dem Mieten geprüft; ein solcher Rechner wird abgegeben und seine Maschine gesperrt.
GRAFIK_PRUEFUNG = "ldconfig -p | grep -q libEGL_nvidia && echo grafik-ok"
GESPERRT = ORDNER / "gesperrt.json"
# 23.12.2026 (Lake Peigneur, Enigma): vier bis fünf Starte je Schnitt, weil Rechner mit 7–100 KB/s oder Last um 600 angenommen wurden.
# Brauchbar waren 5–5,7 MB/s. Gemessen wird nach dem Start mit PROBE_B Zufallsbytes vom Mac aus. Ist auch der nächste Rechner langsam,
# liegt es wohl an der eigenen Leitung: dann wird er mit Hinweis behalten, statt einen nach dem anderen zu verwerfen.
PROBE_B, PROBE_S = 10_000_000, 30
LEITUNG_MIN = float(os.environ.get("MIETWERK_LEITUNG_MIN", "1.0"))  # MB/s
LAST_JE_KERN_MAX = 4.0
SPERRE_LEITUNG_H = 24.0
HAUSMEISTER_STAND = 2  # 2 = sendet den Herzschlag für den Totmannschalter (ZS907); ein laufender älterer Hausmeister wird ersetzt
VERWAIST_S = 600  # so alt ist ein Rechner mit unserem Etikett, der in keinem Pool steht, bevor ihn der Hausmeister abgibt


def gesperrte() -> dict:
    """Maschinen (Vast `machine_id`), die nicht mehr gemietet werden, mit Grund und Zeit."""
    try:
        d = json.loads(GESPERRT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in d.items() if v.get("bis", float("inf")) > time.time()}


def sperren(maschine: object, grund: str, stunden: float = 0) -> None:
    """`stunden` = 0: für immer (kein Grafik-Treiber); sonst befristet (langsame Leitung, überlastet)."""
    if maschine in (None, ""):
        return
    d = gesperrte()
    d[str(maschine)] = {"grund": grund, "zeit": time.strftime("%Y-%m-%d %H:%M"), **({"bis": time.time() + stunden * 3600} if stunden else {})}
    ORDNER.mkdir(parents=True, exist_ok=True)
    GESPERRT.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def ohne_gesperrte(angebote_: list[dict]) -> list[dict]:
    g = gesperrte()
    return [o for o in angebote_ if str(o.get("machine_id", "")) not in g]


@contextlib.contextmanager
def _gesperrt() -> Iterator[dict]:
    ORDNER.mkdir(parents=True, exist_ok=True)
    with open(ORDNER / "pool.lock", "w") as sperre:
        fcntl.flock(sperre, fcntl.LOCK_EX)
        pfad = ORDNER / "pool.json"
        zustand = json.loads(pfad.read_text()) if pfad.exists() else {"rechner": {}}
        yield zustand
        pfad.with_suffix(".tmp").write_text(json.dumps(zustand, indent=1))
        pfad.with_suffix(".tmp").replace(pfad)


def zustand() -> dict:
    with _gesperrt() as z:
        return json.loads(json.dumps(z))


class Platz:
    """Ein belegter Platz auf einem Rechner (Sperrdatei, gilt prozessübergreifend für beide Projekte)."""

    def __init__(self, rechner: Rechner, nr: int, datei):
        self.rechner, self.nr, self._datei = rechner, nr, datei

    def freigeben(self) -> None:
        with contextlib.suppress(Exception):
            fcntl.flock(self._datei, fcntl.LOCK_UN)
            self._datei.close()
        with _gesperrt() as z:
            if (d := z["rechner"].get(str(self.rechner.id))) is not None:
                d["t_letzt"] = time.time()


def _platz_nehmen(r: Rechner) -> Platz | None:
    (ORDNER / "plaetze").mkdir(parents=True, exist_ok=True)
    for nr in range(r.plaetze):
        f = open(ORDNER / "plaetze" / f"{r.id}_{nr}.lock", "w")  # noqa: SIM115  (bleibt offen, solange der Platz belegt ist)
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return Platz(r, nr, f)
        except BlockingIOError:
            f.close()
    return None


def voll(rechner_id: int, plaetze: int) -> bool:
    """Alle Plätze belegt? (Reels-Sitzung 13.12.: ein voller warmer Rechner galt als „fertig“, das andere Projekt wartete unbegrenzt.)"""
    (ORDNER / "plaetze").mkdir(parents=True, exist_ok=True)
    for nr in range(plaetze):
        with open(ORDNER / "plaetze" / f"{rechner_id}_{nr}.lock", "w") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(f, fcntl.LOCK_UN)
                return False
            except BlockingIOError:
                continue
    return True


def belegt(rechner_id: int, plaetze: int) -> bool:
    (ORDNER / "plaetze").mkdir(parents=True, exist_ok=True)
    for nr in range(plaetze):
        with open(ORDNER / "plaetze" / f"{rechner_id}_{nr}.lock", "w") as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(f, fcntl.LOCK_UN)
            except BlockingIOError:
                return True
    return False


def gehalten(d: dict) -> bool:
    """Besorgt gerade ein lebender Lauf noch weitere Rechner und hält diesen dafür bereit? (23.12.: vier Rechner nacheinander gemietet, die ersten
    galten nach 5 Min. als Leerlauf und wurden abgegeben, bevor ihre Arbeit begann.)"""
    if not (pid := d.get("haelt")):
        return False
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _loslassen() -> None:
    with _gesperrt() as z:
        for d in z["rechner"].values():
            if d.get("haelt") == os.getpid():
                d.pop("haelt")
                d["t_letzt"] = time.time()


def _ist_hausmeister(pid: int) -> bool:
    """Läuft unter dieser Nummer wirklich ein Hausmeister? (Die Nummer aus einer alten Datei kann längst einem fremden Programm gehören:
    dann hielt die bloße Abfrage „lebt“ einen neuen Start für immer auf.)"""
    try:
        r = subprocess.run(["ps", "-p", str(pid), "-o", "command="], check=False, capture_output=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return b"mietwerk.hausmeister" in r.stdout


def _hausmeister_starten() -> None:
    """Der Hausmeister gibt Rechner ab und sendet ihnen den Herzschlag (`vast.totmann`). Läuft noch einer aus einem älteren Stand (ohne
    Herzschlag), wird er ersetzt: sonst gäben sich neu gemietete Rechner nach `TOTMANN_S` mitten in der Arbeit selbst ab."""
    pid_datei, stand_datei = ORDNER / "hausmeister.pid", ORDNER / "hausmeister.stand"
    if pid_datei.exists():
        with contextlib.suppress(ValueError, ProcessLookupError, PermissionError, OSError):
            pid = int(pid_datei.read_text())
            if _ist_hausmeister(pid):
                if stand_datei.exists() and stand_datei.read_text().strip() == str(HAUSMEISTER_STAND):
                    return
                os.kill(pid, signal.SIGTERM)
    log = open(ORDNER / "hausmeister.log", "a")  # noqa: SIM115
    p = subprocess.Popen([sys.executable, "-m", "mietwerk.hausmeister"], cwd=str(Path(__file__).resolve().parents[1]),
                         stdout=log, stderr=log, start_new_session=True)  # fmt: skip
    pid_datei.write_text(str(p.pid))
    stand_datei.write_text(str(HAUSMEISTER_STAND))


def ausgefallen(r: Rechner, grund: str, melden=print) -> None:
    """Ein Rechner ist mitten in der Arbeit weggebrochen (nicht mehr erreichbar): aus dem Pool nehmen und abgeben, damit ihn kein
    Auftrag mehr bekommt (Reels 15.12.2026: „Connection … closed by remote host“, der Auftrag war verloren)."""
    melden(f"  Rechner {r.id} ({r.name}) ausgefallen: {grund[:160]}; wird abgegeben")
    with _gesperrt() as z:
        z["rechner"].pop(str(r.id), None)
    with contextlib.suppress(MietFehler):
        r.abgeben()


def _belegt(z: dict, projekt: str) -> tuple[int, int]:
    """(alle, dieses Projekt): laufende, startende und reservierte Rechner; verfallene Reservierungen werden dabei entfernt."""
    jetzt = time.time()
    res = z.setdefault("reserviert", {})
    for k in [k for k, d in res.items() if jetzt - d.get("t", 0) > RESERVIERUNG_S]:
        res.pop(k)
    aktiv = [d for d in z["rechner"].values() if d.get("status") in ("laeuft", "startet")] + list(res.values())
    return len(aktiv), sum(1 for d in aktiv if d.get("projekt") == projekt)


def _reservieren(projekt: str) -> str | None:
    """Einen Platz unter der gemeinsamen Obergrenze reservieren; None, wenn sie erreicht ist."""
    with _gesperrt() as z:
        alle, eigene = _belegt(z, projekt)
        if alle >= GESAMT or eigene >= (JE_PROJEKT or GESAMT):
            return None
        k = f"res-{os.getpid()}-{time.time_ns()}"
        z["reserviert"][k] = {"projekt": projekt, "t": time.time()}
        return k


def _reservierung_weg(k: str) -> None:
    with _gesperrt() as z:
        z.setdefault("reserviert", {}).pop(k, None)


def grenze_text() -> str:
    """„Grenze 8 erreicht, warte auf Platz (n/8, davon youtube x, reel y)“ (Bitte der YouTube-Sitzung 21.12.2026)."""
    with _gesperrt() as z:
        _belegt(z, "")
        aktiv = [d for d in z["rechner"].values() if d.get("status") in ("laeuft", "startet")] + list(z["reserviert"].values())
    je: dict[str, int] = {}
    for d in aktiv:
        je[d.get("projekt") or "ohne Angabe"] = je.get(d.get("projekt") or "ohne Angabe", 0) + 1
    teile = ", ".join(f"{p} {n}" for p, n in sorted(je.items()))
    return f"Grenze {GESAMT} erreicht, warte auf Platz ({len(aktiv)}/{GESAMT}" + (f", davon {teile})" if teile else ")") + (
        f"; je Projekt höchstens {JE_PROJEKT}" if JE_PROJEKT else "")


def _eigene_auf_vast() -> list[dict]:
    """Alle Rechner auf Vast mit unserem Etikett; fremde Etiketten kommen hier nie vor."""
    from .vast import api

    return [i for i in api("GET", "/instances/?owner=me").get("instances") or [] if str(i.get("label") or "").startswith(f"{MARKE}-")]


def _vast_abgeben(i: dict, grund: str, melden=print) -> None:
    Rechner(int(i["id"]), str(i.get("gpu_name") or "?"), 0.0, 1, 1024).abgeben()
    melden(f"  Rechner {i['id']} ({i.get('label')}) abgegeben: {grund}")


def abgelehnt_aber_da(marke: str, melden=print) -> int:
    """Nach einer abgelehnten Miete nachsehen, ob Vast doch einen Rechner angelegt hat (23.12.: so liefen zwei unbemerkt, rund 10 $). Jede
    Miete trägt ein eigenes Etikett, darum trifft das nie einen Rechner eines anderen Laufs."""
    n = 0
    try:
        for i in _eigene_auf_vast():
            if i.get("label") == marke:
                _vast_abgeben(i, "Miete war als abgelehnt gemeldet", melden)
                n += 1
    except MietFehler as e:
        melden(f"  Nachsehen nach abgelehnter Miete ging nicht ({str(e)[:120]}); der Hausmeister holt es nach")
    return n


def verwaiste_abgeben(melden=print) -> int:
    """Rechner mit unserem Etikett, die in keinem Pool-Eintrag stehen: älter als `VERWAIST_S` abgeben, jüngere nur zählen (sie werden
    vielleicht gerade gemietet). Liefert, wie viele jüngere noch offen sind."""
    offen = 0
    for i in _eigene_auf_vast():
        with _gesperrt() as z:
            if str(i["id"]) in z["rechner"]:
                continue
        alter = time.time() - float(i.get("start_date") or time.time())
        if alter < VERWAIST_S:
            offen += 1
            continue
        try:
            _vast_abgeben(i, f"verwaist, {alter / 3600:.1f} h ohne Eintrag im Pool", melden)
        except MietFehler as e:
            offen += 1
            melden(f"  Rechner {i['id']} verwaist, Abgeben ging nicht: {str(e)[:120]}")
    return offen


def leitung_und_last(r: Rechner) -> tuple[float, float]:
    """(MB/s vom Mac zum Rechner, Last je Kern)."""
    last = r.ssh("cut -d' ' -f1 /proc/loadavg; nproc", 30, still=True).stdout.split()
    je_kern = float(last[0]) / max(float(last[1]), 1.0) if len(last) >= 2 else 0.0
    daten, t = os.urandom(PROBE_B), time.time()
    ok = r.ssh("cat > /dev/null", PROBE_S, eingabe=daten, still=True).returncode == 0
    return (PROBE_B / 1e6 / max(time.time() - t, 1e-3) if ok else 0.0), je_kern


class _Grenze(Exception):
    """Die gemeinsame Obergrenze ist erreicht und kein laufender Rechner steht zur Verfügung."""


def rechner_besorgen(anzahl: int, projekt: str, melden=print, gpu_ram_mb: float = 0, ohne: set[str] | None = None, festpreis: bool = False) -> list[Rechner]:
    """Wie `_besorgen`; ist die gemeinsame Obergrenze (`GESAMT`, `JE_PROJEKT`) erreicht und kein Rechner da, wird alle
    `GRENZE_TAKT_S` neu geprüft, höchstens `GRENZE_WARTEN_S`."""
    frist = time.time() + GRENZE_WARTEN_S
    gemeldet = False
    while True:
        try:
            return _besorgen(anzahl, projekt, melden, gpu_ram_mb, ohne, festpreis)
        except _Grenze:
            if not gemeldet:
                melden(f"  {grenze_text()}")
                gemeldet = True
            if time.time() > frist:
                raise MietFehler(f"Obergrenze der Rechner erreicht (gesamt {GESAMT}, je Projekt {JE_PROJEKT or GESAMT}); {GRENZE_WARTEN_S} s gewartet") from None
            time.sleep(GRENZE_TAKT_S)
        finally:
            _loslassen()


def _besorgen(anzahl: int, projekt: str, melden=print, gpu_ram_mb: float = 0, ohne: set[str] | None = None, festpreis: bool = False) -> list[Rechner]:
    """Bis zu `anzahl` laufende Rechner: erst warme aus dem Pool, dann gestoppte wecken, dann neu mieten. Neue Rechner zahlt das
    Projekt, das sie mietet (Einrichten), die Arbeit zahlt jedes Projekt für seine Plätze (`kasse`).
    `gpu_ram_mb`: Mindest-Grafikspeicher des Auftrags (Reels 15.12.2026: das Klangmodell braucht 16 GB, zweimal kam eine RTX 3060 mit
    12 GB); kleinere Rechner im Pool werden übersprungen, Angebote danach gefiltert. `ohne`: Rechner (Nummern), die nicht in Frage
    kommen (eben ausgefallen). `festpreis`: nur Rechner, die nicht überboten werden können (kurze Pflichtschritte: Schnitt, 4K)."""
    ohne = ohne or set()
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("MIETWERK_IN_TESTS") != "1":
        raise MietFehler("Tests mieten nie Rechner (13.12.: alte Tests hatten Aufträge an den warmen Rechner geschickt)")
    anzahl = max(1, min(anzahl, HOECHSTENS))
    fertig: list[Rechner] = []
    volle: list[Rechner] = []  # laufend, aber ganz belegt: Rückfall, wenn die Obergrenze kein Mieten erlaubt
    with _gesperrt() as z:
        eintraege = list(z["rechner"].values())
    for d in sorted(eintraege, key=lambda d: d.get("status") != "laeuft"):
        if len(fertig) >= anzahl:
            break
        r = Rechner.aus_daten(d)
        if str(r.id) in ohne or float(r.gpu_ram_mb or 0) < gpu_ram_mb:
            continue  # ausgefallen oder zu wenig Grafikspeicher für diesen Auftrag
        if festpreis and not r.fest:
            continue
        if d.get("status") == "laeuft" and voll(r.id, r.plaetze):
            volle.append(r)
            continue  # ganz belegt (anderer Lauf): zählt nicht, es wird dazugemietet (bis HOECHSTENS)
        try:
            if d.get("status") == "gestoppt":
                melden(f"  Rechner {r.id} ({r.name}) wird geweckt …")
                r.wecken()
                r.warten(frist=WECKFRIST_S)
            elif b"bereit" not in r.ssh("echo bereit", 30, still=True).stdout:
                r.warten(frist=WECKFRIST_S)
        except MietFehler as e:
            melden(f"  Rechner {r.id} ({r.name}) verworfen: {str(e)[:200]}")
            with contextlib.suppress(MietFehler):
                r.abgeben()
            with _gesperrt() as z:
                z["rechner"].pop(str(r.id), None)
            continue
        with _gesperrt() as z:
            z["rechner"][str(r.id)] = {**r.daten(), "status": "laeuft", "t_letzt": time.time(), "t_start": d.get("t_start", time.time()), "haelt": os.getpid()}
        fertig.append(r)
    if len(fertig) < anzahl:
        if not (k := _reservieren(projekt)):  # Obergrenze erreicht: mit dem weiterarbeiten, was läuft
            if fertig or volle:
                return fertig or volle[:anzahl]
            raise _Grenze
        _reservierung_weg(k)  # nur der Blick; reserviert wird je Miete unten
        pub = ssh_schluessel()
        art = {"festpreis": True} if festpreis else {}
        kandidaten = angebote(**art)
        if not kandidaten:  # Notweg (Bitte YouTube 13.12.): nicht still hängen, sondern mit Hinweis die alte Grenze
            from .vast import BANDBREITE_MAX, BANDBREITE_NOT

            kandidaten = angebote(bandbreite_max=BANDBREITE_NOT, **art)
            if kandidaten:
                melden(f"  Hinweis: kein Angebot mit Bandbreite ≤ {BANDBREITE_MAX} $/GB; Notweg bis {BANDBREITE_NOT} $/GB")
        kandidaten = [o for o in ohne_gesperrte(kandidaten) if float(o.get("gpu_ram") or 0) >= gpu_ram_mb]
        if not kandidaten and not fertig:
            raise MietFehler("Kein passendes Angebot (moderne Karte, Europa, Höchstpreis, Bandbreite"
                             + (f", mindestens {gpu_ram_mb:.0f} MB Grafikspeicher)" if gpu_ram_mb else ")"))
        versuche = langsame = 0
        while len(fertig) < anzahl and kandidaten and versuche < anzahl + 3 + langsame:
            versuche += 1
            if not (k := _reservieren(projekt)):
                break  # Obergrenze erreicht (ein anderer Prozess hat eben gemietet)
            o = kandidaten.pop(0)
            t0, marke = time.time(), f"{MARKE}-{projekt}-{time.time_ns() // 1000 % 10**10}"
            try:
                r = Rechner.mieten(o, marke, pub)
            except MietFehler as e:
                _reservierung_weg(k)
                melden(f"  Angebot {o['id']} abgelehnt: {str(e)[:200]}")
                abgelehnt_aber_da(marke, melden)
                continue
            with _gesperrt() as z:  # sofort eintragen: die Notbremse findet ihn auch nach einem Absturz
                z["rechner"][str(r.id)] = {**r.daten(), "status": "startet", "t_letzt": time.time(), "t_start": t0, "projekt": projekt, "haelt": os.getpid()}
                z.setdefault("reserviert", {}).pop(k, None)
            _hausmeister_starten()  # schon jetzt: scheitert oder stirbt dieser Lauf, gibt er den Rechner ab
            melden(f"  Rechner {r.id} gemietet: {r.name}, {r.preis:.3f} $/h, {r.plaetze} Plätze")
            try:
                r.warten()
                pruef = r.ssh("test -f /hf/.fertig && nvidia-smi --query-gpu=name --format=csv,noheader", 60)
                if pruef.returncode != 0:
                    raise MietFehler("Startpaket unvollständig oder keine Grafikkarte")
                if b"grafik-ok" not in r.ssh(GRAFIK_PRUEFUNG, 60, still=True).stdout:
                    sperren(o.get("machine_id"), f"{r.name}: kein Grafik-Treiber im Container (WebGL nur auf dem Prozessor)")
                    raise MietFehler("Grafikkarte ohne Grafik-Treiber im Container (kein libEGL_nvidia): WebGL liefe auf dem Prozessor; Maschine gesperrt")
                tempo, last = leitung_und_last(r)
                if last > LAST_JE_KERN_MAX:
                    sperren(o.get("machine_id"), f"{r.name}: überlastet (Last {last:.0f} je Kern)", SPERRE_LEITUNG_H)
                    raise MietFehler(f"überlastet (Last {last:.0f} je Kern); Maschine {SPERRE_LEITUNG_H:.0f} h gesperrt")
                if tempo < LEITUNG_MIN:
                    langsame += 1
                    if langsame == 1:
                        sperren(o.get("machine_id"), f"{r.name}: Leitung {tempo:.2f} MB/s", SPERRE_LEITUNG_H)
                        raise MietFehler(f"Leitung nur {tempo:.2f} MB/s (nötig {LEITUNG_MIN}); Maschine {SPERRE_LEITUNG_H:.0f} h gesperrt")
                    melden(f"  Hinweis: auch dieser Rechner nur {tempo:.2f} MB/s, vermutlich ist die eigene Leitung belegt; er wird behalten")
                melden(f"  Rechner {r.id}: Leitung {tempo:.1f} MB/s, Last {last:.1f} je Kern")
                melden(f"  Rechner {r.id} bereit nach {time.time() - t0:.0f} s ({pruef.stdout.decode().strip()})")
            except MietFehler as e:
                melden(f"  Rechner {r.id} ({r.name}) verworfen: {str(e)[:200]}")
                with contextlib.suppress(MietFehler):
                    r.abgeben()
                kasse.buchen(projekt, "einrichten (verworfen)", (time.time() - t0) / 3600 * r.preis, time.time() - t0, r.name, r.id)
                with _gesperrt() as z:
                    z["rechner"].pop(str(r.id), None)
                continue
            kasse.buchen(projekt, "einrichten", (time.time() - t0) / 3600 * r.preis, time.time() - t0, r.name, r.id)
            with _gesperrt() as z:
                z["rechner"][str(r.id)].update({**r.daten(), "status": "laeuft", "t_letzt": time.time()})
            fertig.append(r)
    if not fertig and volle:
        return volle[:anzahl]  # Obergrenze erreicht: auf einen Platz eines laufenden Rechners warten (`platz_warten`)
    if not fertig:
        raise MietFehler("Kein Rechner bereit")
    _hausmeister_starten()
    return fertig


def platz_warten(rechner: list[Rechner], halt) -> Platz | None:
    """Den nächsten freien Platz auf einem der Rechner (wartet, bis einer frei wird; `halt()` bricht ab)."""
    while not halt():
        for r in rechner:
            if p := _platz_nehmen(r):
                return p
        time.sleep(1)
    return None


def notbremse() -> int:
    """Alle Mietwerk-Rechner abgeben (auch nach einem Absturz), dazu die alten Etiketten der Vorläufer."""
    from .vast import api

    n = 0
    for i in api("GET", "/instances/?owner=me").get("instances") or []:
        if str(i.get("label") or "").startswith(MARKE):
            api("DELETE", f"/instances/{i['id']}/", {})
            print(f"Rechner {i['id']} ({i.get('gpu_name')}, {i.get('actual_status')}, {i.get('label')}) abgegeben")
            n += 1
    with _gesperrt() as z:
        z["rechner"] = {}
    return n
