"""Ein Lauf: Stapel von Render-Paketen auf die Plätze des Pools verteilen (beide Projekte gleich).

Die Projekte geben nur: ihren Namen, das Modul mit der Render-Funktion (z. B. `drehwerk.py`, `_hf_lauf(paket, gpu)`), ihre Daten
(Puppen, Schriften: {Zielpfad auf dem Rechner: lokale Datei}, nur Fehlendes wird hochgeladen) und die Stapel. Zurück kommt je Stapel
die Liste der Ergebnisse, sobald alle seine Pakete fertig sind (wie `drehwerk.hf_stapel_viele`). Bühne (Grafikkarte) und Tafeln
(`gpu=False`) laufen auf denselben Rechnern."""

from __future__ import annotations

import base64
import json
import math
import os
import pickle
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import kasse, pool
from .vast import MietFehler, Rechner

ARBEITER = Path(__file__).with_name("arbeiter.py")
# PRODUCER_PLAYER_READY_TIMEOUT_MS: HyperFrames wartet sonst nur 45 s auf den Aufbau der Szene; große Szenen (viele Puppen, große
# Räume) brauchen länger (YouTube q202 ZS245, Reels q016 13.12.: „buildReady … weg“ nach 45 s). Gilt so für beide Projekte.
SZENEN_JE_RECHNER = int(os.environ.get("MIETWERK_SZENEN_JE_RECHNER", "40"))  # kleiner = mehr Rechner zugleich (schwere Szenen)
SCHAETZ_S_JE_SZENE = 150  # gemessen 13.12. (q202, moderne Karte ≈ 155 s auf Modal-L4); nach Läufen nachführen


def _auspacken(roh: bytes) -> dict:
    def um(w):
        if isinstance(w, dict):
            return base64.b64decode(w["__b64__"]) if set(w) == {"__b64__"} else {k: um(v) for k, v in w.items()}
        if isinstance(w, list):
            return [um(v) for v in w]
        return w

    return um(json.loads(roh.decode("utf-8")))


def _vorbereiten(r: Rechner, projekt: str, modul: Path, daten: dict[str, Path], fertig: set, sperre: threading.Lock) -> None:
    """Code und Daten des Projekts auf den Rechner (einmal je Lauf und Rechner; nur, was fehlt)."""
    with sperre:
        if (r.id, projekt) in fertig:
            return
        dateien = {f"/mw/{projekt}/{modul.name}": modul, "/mw/arbeiter.py": ARBEITER, **daten}
        t = time.time()
        b = r.abgleichen(dateien)
        if b:
            print(f"  Rechner {r.id}: {b / 1e6:.0f} MB für {projekt} hochgeladen in {time.time() - t:.0f} s", flush=True)
        fertig.add((r.id, projekt))


def stapel_viele(projekt: str, modul: Path, daten: dict[str, Path], stapel: list[tuple[str, list[dict], float]], gpu: bool = True,
                 umgebung: dict[str, str] | None = None, buchen: Callable[[str, float, float, str], None] | None = None,
                 zeitlimit_s: int = 1800) -> Iterator[tuple[int, list[dict]]]:  # fmt: skip
    """`umgebung`: zusätzliche Variablen je Paket (z. B. HF_PUPPEN, HF_FONTS). `buchen(posten, usd, sek, rechner)`: Buchung in der
    Kasse des Projekts (zusätzlich zum gemeinsamen Kostenbuch)."""
    jobs = [(n, k, p) for n, (_, pakete, _) in enumerate(stapel) for k, p in enumerate(pakete)]
    if not jobs:
        return
    t0 = time.time()
    anzahl = max(1, math.ceil(len(jobs) / SZENEN_JE_RECHNER))
    schaetzung = anzahl * 0.3 * (0.05 + len(jobs) * SCHAETZ_S_JE_SZENE / 3600 / max(1, anzahl * 4))
    g = kasse.pruefen(schaetzung)
    print(f"Mietwerk ({projekt}): {len(jobs)} Pakete, bis {anzahl} Rechner, geschätzt ≈ {schaetzung:.2f} $, Guthaben {g:.2f} $", flush=True)
    rechner = pool.rechner_besorgen(anzahl, projekt, melden=lambda s: print(s, flush=True))
    vorbereitet: set = set()
    sperre = threading.Lock()
    offen = list(jobs)
    ergebnisse: dict[int, dict[int, dict]] = {n: {} for n in range(len(stapel))}
    gemeldet: set[int] = set()
    fertige: list[int] = []
    ende = threading.Event()
    env_fest = " ".join(f"{k}={v}" for k, v in {"HYPERFRAMES_RENDER_LOCK": "off", "PRODUCER_PLAYER_READY_TIMEOUT_MS": "180000", **(umgebung or {})}.items())

    def arbeit() -> None:
        while True:
            with sperre:
                if not offen:
                    return
            platz = pool.platz_warten(rechner, halt=lambda: not offen or ende.is_set())
            if platz is None:
                return
            with sperre:
                if not offen:
                    platz.freigeben()
                    return
                n, k, p = offen.pop(0)
            r, w = platz.rechner, f"/tmp/mw_{projekt}_{platz.nr}"
            t = time.time()
            try:
                _vorbereiten(r, projekt, modul, daten, vorbereitet, sperre)
                r.hoch({f"{w}/ein.pkl": pickle.dumps([p])})
                befehl = (f"mkdir -p {w}; rm -f {w}/aus.json; {env_fest} HF_TMP={w} python3 /mw/arbeiter.py /mw/{projekt}/{modul.name} "
                          f"_hf_lauf {w}/ein.pkl {w}/aus.json {int(gpu)} > {w}/lauf.log 2>&1; test -f {w}/aus.json")  # fmt: skip
                res = r.ssh(befehl, zeitlimit_s)
                if res.returncode != 0:
                    log = r.ssh(f"tail -c 1500 {w}/lauf.log", 60, still=True).stdout.decode(errors="replace")
                    raise MietFehler(f"Paket auf {r.id} gescheitert: {log[-800:]}")
                e = _auspacken(r.holen(f"{w}/aus.json"))["ergebnisse"][0]
            except Exception as ex:  # noqa: BLE001  (das Paket gilt als gescheitert, der Platz arbeitet weiter)
                e = {"gpu": "", "schritte": {}, "pruefung": {"fehler": [f"Mietwerk: {str(ex)[:500]}"]}, "sek": 0.0}
            finally:
                platz.freigeben()
            sek = time.time() - t
            usd = sek / 3600 * r.preis / r.plaetze  # je Platz der Anteil des Rechners
            kasse.buchen(projekt, f"paket {stapel[n][0]}", usd, sek, r.name, r.id)
            if buchen:
                buchen(f"vast {stapel[n][0]}", usd, sek, r.name)
            with sperre:
                ergebnisse[n][k] = e
                if len(ergebnisse[n]) == len(stapel[n][1]):
                    fertige.append(n)

    gesamt_plaetze = sum(r.plaetze for r in rechner)
    pool_ex = ThreadPoolExecutor(max_workers=gesamt_plaetze)
    laeufe = [pool_ex.submit(arbeit) for _ in range(gesamt_plaetze)]
    try:
        while True:
            with sperre:
                neu = [n for n in fertige if n not in gemeldet]
            for n in neu:
                gemeldet.add(n)
                yield n, [ergebnisse[n][k] for k in range(len(stapel[n][1]))]
            if all(f.done() for f in laeufe):
                with sperre:
                    rest = [n for n in fertige if n not in gemeldet]
                for n in rest:
                    gemeldet.add(n)
                    yield n, [ergebnisse[n][k] for k in range(len(stapel[n][1]))]
                break
            time.sleep(1)
    finally:
        ende.set()
        pool_ex.shutdown(wait=False, cancel_futures=True)
    print(f"Mietwerk ({projekt}) fertig nach {time.time() - t0:.0f} s; Rechner bleiben {pool.LEERLAUF_S // 60} Min. warm", flush=True)
    if offen_stapel := [n for n in range(len(stapel)) if n not in gemeldet]:
        raise MietFehler(f"{len(offen_stapel)} Stapel ohne Ergebnis")


def ausfuehren(projekt: str, skript: Path, hoch: dict[str, Path], runter: list[str], befehl: str, ziel: Path,
               buchen: Callable[[str, float, float, str], None] | None = None, zeitlimit_s: int = 3600,
               schaetzung_usd: float = 0.03) -> dict[str, Path]:  # fmt: skip
    """CPU-Arbeit (z. B. der Schnitt) auf einem freien Platz des Pools: Dateien hoch ({Zielpfad: lokale Datei}, nur was fehlt),
    `befehl` ausführen (Pfade unter `/mw/<projekt>/…`), Dateien `runter` nach `ziel/` holen. Liefert {Pfad auf dem Rechner: lokal}."""
    kasse.pruefen(schaetzung_usd)
    rechner = pool.rechner_besorgen(1, projekt, melden=lambda s: print(s, flush=True))
    platz = pool.platz_warten(rechner, halt=lambda: False)
    r, t = platz.rechner, time.time()
    try:
        r.abgleichen({f"/mw/{projekt}/{skript.name}": skript, **hoch})
        res = r.ssh(befehl, zeitlimit_s)
        if res.returncode != 0:
            raise MietFehler(f"{projekt}: Befehl gescheitert: {(res.stdout + res.stderr).decode(errors='replace')[-800:]}")
        ziel.mkdir(parents=True, exist_ok=True)
        aus = {}
        for pfad in runter:
            aus[pfad] = r.holen_datei(pfad, ziel / Path(pfad).name, zeitlimit_s)
        return aus
    finally:
        platz.freigeben()
        sek = time.time() - t
        usd = sek / 3600 * r.preis / r.plaetze
        kasse.buchen(projekt, f"cpu {skript.stem}", usd, sek, r.name, r.id)
        if buchen:
            buchen(f"vast {skript.stem}", usd, sek, r.name)
