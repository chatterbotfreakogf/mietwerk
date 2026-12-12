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


def _hausmeister_starten() -> None:
    pid_datei = ORDNER / "hausmeister.pid"
    if pid_datei.exists():
        with contextlib.suppress(ValueError, ProcessLookupError, PermissionError):
            os.kill(int(pid_datei.read_text()), 0)
            return
    log = open(ORDNER / "hausmeister.log", "a")  # noqa: SIM115
    p = subprocess.Popen([sys.executable, "-m", "mietwerk.hausmeister"], cwd=str(Path(__file__).resolve().parents[1]),
                         stdout=log, stderr=log, start_new_session=True)  # fmt: skip
    pid_datei.write_text(str(p.pid))


def rechner_besorgen(anzahl: int, projekt: str, melden=print) -> list[Rechner]:
    """Bis zu `anzahl` laufende Rechner: erst warme aus dem Pool, dann gestoppte wecken, dann neu mieten. Neue Rechner zahlt das
    Projekt, das sie mietet (Einrichten), die Arbeit zahlt jedes Projekt für seine Plätze (`kasse`)."""
    if os.environ.get("PYTEST_CURRENT_TEST") and os.environ.get("MIETWERK_IN_TESTS") != "1":
        raise MietFehler("Tests mieten nie Rechner (13.12.: alte Tests hatten Aufträge an den warmen Rechner geschickt)")
    anzahl = max(1, min(anzahl, HOECHSTENS))
    fertig: list[Rechner] = []
    with _gesperrt() as z:
        eintraege = list(z["rechner"].values())
    for d in sorted(eintraege, key=lambda d: d.get("status") != "laeuft"):
        if len(fertig) >= anzahl:
            break
        r = Rechner.aus_daten(d)
        if d.get("status") == "laeuft" and voll(r.id, r.plaetze):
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
            z["rechner"][str(r.id)] = {**r.daten(), "status": "laeuft", "t_letzt": time.time(), "t_start": d.get("t_start", time.time())}
        fertig.append(r)
    if len(fertig) < anzahl:
        pub = ssh_schluessel()
        kandidaten = angebote()
        if not kandidaten and not fertig:
            raise MietFehler("Kein passendes Angebot (moderne Karte, Europa, Höchstpreis)")
        versuche = 0
        while len(fertig) < anzahl and kandidaten and versuche < anzahl + 3:
            versuche += 1
            o = kandidaten.pop(0)
            t0 = time.time()
            try:
                r = Rechner.mieten(o, f"{MARKE}-{projekt}", pub)
            except MietFehler as e:
                melden(f"  Angebot {o['id']} abgelehnt: {str(e)[:200]}")
                continue
            with _gesperrt() as z:  # sofort eintragen: die Notbremse findet ihn auch nach einem Absturz
                z["rechner"][str(r.id)] = {**r.daten(), "status": "startet", "t_letzt": time.time(), "t_start": t0}
            melden(f"  Rechner {r.id} gemietet: {r.name}, {r.preis:.3f} $/h, {r.plaetze} Plätze")
            try:
                r.warten()
                pruef = r.ssh("test -f /hf/.fertig && nvidia-smi --query-gpu=name --format=csv,noheader", 60)
                if pruef.returncode != 0:
                    raise MietFehler("Startpaket unvollständig oder keine Grafikkarte")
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
