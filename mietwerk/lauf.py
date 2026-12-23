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
# Fällt ein Rechner mitten in der Arbeit aus (nicht mehr erreichbar), läuft das Paket oder der Auftrag noch einmal auf einem anderen
# Rechner (Reels 15.12.2026: „Connection … closed by remote host“, Auftrag verloren). Scheitert dagegen die Arbeit selbst auf einem
# erreichbaren Rechner, wird nichts wiederholt (das wäre ein Fehler im Auftrag und kostete nur noch einmal).
VERSUCHE_BEI_AUSFALL = 2
# Pakete sind klein und können nichts dafür, wenn ihr Rechner wegfällt: Bethke, 23.12.2026, sechs Rechner in einer Stunde überboten, viele
# Pakete traf es zweimal. Erst nach so vielen Ausfällen gilt ein Paket als gescheitert.
VERSUCHE_JE_PAKET = 5
ERSATZ_PAUSEN_S = (0, 30, 90)  # so oft wird Ersatz gesucht, bevor der Lauf mit klarer Meldung endet


def _erreichbar(r: Rechner, mal: int = 3) -> bool:
    """Antwortet der Rechner? Dreimal mit Pause gefragt, damit ein kurzer Netzaussetzer keinen gesunden Rechner kostet."""
    for i in range(mal):
        if b"bereit" in r.ssh("echo bereit", 20, still=True).stdout:
            return True
        if i < mal - 1:
            time.sleep(5)
    return False


class _Ausfall(MietFehler):
    """Der Rechner ist weg (nicht der Auftrag gescheitert)."""


def _auspacken(roh: bytes) -> dict:
    def um(w):
        if isinstance(w, dict):
            return base64.b64decode(w["__b64__"]) if set(w) == {"__b64__"} else {k: um(v) for k, v in w.items()}
        if isinstance(w, list):
            return [um(v) for v in w]
        return w

    return um(json.loads(roh.decode("utf-8")))


def _vorbereiten(r: Rechner, projekt: str, modul: Path, daten: dict[str, Path], fertig: set, sperren: dict, sperre: threading.Lock) -> None:
    """Code und Daten des Projekts auf den Rechner (einmal je Lauf und Rechner; nur, was fehlt). Die Sperre gilt je Rechner: mit einer
    gemeinsamen standen beim Hochladen (453 MB) alle anderen Rechner still, galten als Leerlauf und fertige Pakete wurden nicht abgelegt
    (Bethke, 23.12.2026)."""
    with sperre:
        eigene = sperren.setdefault(r.id, threading.Lock())
    with eigene:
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
                 zeitlimit_s: int = 1800, festpreis: bool = False) -> Iterator[tuple[int, list[dict]]]:  # fmt: skip
    """`umgebung`: zusätzliche Variablen je Paket (z. B. HF_PUPPEN, HF_FONTS). `buchen(posten, usd, sek, rechner)`: Buchung in der
    Kasse des Projekts (zusätzlich zum gemeinsamen Kostenbuch).
    `festpreis`: nur Rechner, die niemand überbieten kann. Fallen Rechner aus, besorgt der Lauf Ersatz; bekommt er keinen, endet er mit Meldung,
    er wartet nie ohne Rechner."""
    jobs = [(n, k, p) for n, (_, pakete, _) in enumerate(stapel) for k, p in enumerate(pakete)]
    if not jobs:
        return
    t0 = time.time()
    anzahl = max(1, math.ceil(len(jobs) / SZENEN_JE_RECHNER))
    schaetzung = anzahl * 0.3 * (0.05 + len(jobs) * SCHAETZ_S_JE_SZENE / 3600 / max(1, anzahl * 4))
    g = kasse.pruefen(schaetzung)
    print(f"Mietwerk ({projekt}): {len(jobs)} Pakete, bis {anzahl} Rechner, geschätzt ≈ {schaetzung:.2f} $, Guthaben {g:.2f} $", flush=True)
    fest = {"festpreis": True} if festpreis else {}
    rechner = pool.rechner_besorgen(anzahl, projekt, melden=lambda s: print(s, flush=True), **fest)
    vorbereitet: set = set()
    sperren: dict[int, threading.Lock] = {}
    in_arbeit: set[tuple[int, int]] = set()
    sperre = threading.Lock()
    nachmieten = threading.Lock()
    tote: set[str] = set()  # in diesem Lauf ausgefallene Rechner
    versuche: dict[tuple[int, int], int] = {}
    offen = list(jobs)
    ergebnisse: dict[int, dict[int, dict]] = {n: {} for n in range(len(stapel))}
    gemeldet: set[int] = set()
    fertige: list[int] = []
    ende = threading.Event()
    env_fest = " ".join(f"{k}={v}" for k, v in {"HYPERFRAMES_RENDER_LOCK": "off", "PRODUCER_PLAYER_READY_TIMEOUT_MS": "180000", **(umgebung or {})}.items())

    def arbeit() -> None:
        while True:
            with sperre:
                if ende.is_set() or (not offen and not in_arbeit):
                    return
                warten = not offen  # was noch rechnet, kann mit seinem Rechner ausfallen und zurückkommen: dann braucht es noch Arbeiter
            if warten:
                time.sleep(1)
                continue
            platz = pool.platz_warten(rechner, halt=lambda: not offen or ende.is_set())
            if platz is None:
                continue
            with sperre:
                if not offen or str(platz.rechner.id) in tote:
                    n = None
                else:
                    n, k, p = offen.pop(0)
                    in_arbeit.add((n, k))
            if n is None:
                platz.freigeben()
                continue
            r, w = platz.rechner, f"/tmp/mw_{projekt}_{platz.nr}"
            t = time.time()
            try:
                _vorbereiten(r, projekt, modul, daten, vorbereitet, sperren, sperre)
                r.hoch({f"{w}/ein.pkl": pickle.dumps([p])})
                befehl = (f"mkdir -p {w}; rm -f {w}/aus.json; {env_fest} HF_TMP={w} python3 /mw/arbeiter.py /mw/{projekt}/{modul.name} "
                          f"_hf_lauf {w}/ein.pkl {w}/aus.json {int(gpu)} > {w}/lauf.log 2>&1; test -f {w}/aus.json")  # fmt: skip
                res = r.auftrag(befehl, f"{w}/ende", zeitlimit_s)
                if res.returncode != 0:
                    log = r.ssh(f"tail -c 1500 {w}/lauf.log", 60, still=True).stdout.decode(errors="replace")
                    raise MietFehler(f"Paket auf {r.id} gescheitert: {log[-800:]}")
                e = _auspacken(r.holen(f"{w}/aus.json"))["ergebnisse"][0]
            except Exception as ex:  # noqa: BLE001  (das Paket gilt als gescheitert, der Platz arbeitet weiter)
                e = {"gpu": "", "schritte": {}, "pruefung": {"fehler": [f"Mietwerk: {str(ex)[:500]}"]}, "sek": 0.0}
                if str(r.id) in tote or not _erreichbar(r):  # der Rechner ist weg: Paket auf einem anderen noch einmal
                    with sperre:
                        erst = str(r.id) not in tote
                        tote.add(str(r.id))
                        if r in rechner:
                            rechner.remove(r)
                        versuche[(n, k)] = versuche.get((n, k), 1) + 1
                        nochmal = versuche[(n, k)] <= VERSUCHE_JE_PAKET
                    if erst:
                        pool.ausgefallen(r, str(ex), melden=lambda s: print(s, flush=True))
                    if nochmal or offen:
                        with nachmieten:
                            for pause in ERSATZ_PAUSEN_S if not rechner and not ende.is_set() else ():
                                time.sleep(pause)
                                try:
                                    rechner.extend(pool.rechner_besorgen(1, projekt, melden=lambda s: print(s, flush=True), ohne=tote, **fest))
                                    break
                                except MietFehler as mf:
                                    print(f"  kein Ersatzrechner: {str(mf)[:160]}", flush=True)
                            if not rechner:  # ohne Rechner warten die übrigen Pakete sonst ewig: sie gelten als gescheitert
                                with sperre:
                                    while offen:
                                        n2, k2, _ = offen.pop(0)
                                        ergebnisse[n2][k2] = {"gpu": "", "schritte": {}, "pruefung": {"fehler": ["Mietwerk: kein Rechner mehr (ausgefallen, kein Ersatz)"]}, "sek": 0.0}
                                        if len(ergebnisse[n2]) == len(stapel[n2][1]) and n2 not in fertige:
                                            fertige.append(n2)
                        nochmal = nochmal and bool(rechner)
                    if nochmal:
                        print(f"  Paket {stapel[n][0]} #{k + 1}: Rechner {r.id} ausgefallen, läuft noch einmal auf einem anderen", flush=True)
                        with sperre:
                            offen.append((n, k, p))
                            in_arbeit.discard((n, k))
                        e = None
            finally:
                platz.freigeben()
            sek = time.time() - t
            usd = sek / 3600 * r.preis / r.plaetze  # je Platz der Anteil des Rechners
            kasse.buchen(projekt, f"paket {stapel[n][0]}", usd, sek, r.name, r.id)
            if buchen:
                buchen(f"vast {stapel[n][0]}", usd, sek, r.name)
            if e is None:
                continue
            with sperre:
                ergebnisse[n][k] = e
                in_arbeit.discard((n, k))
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
            if neu and len(stapel) >= 20 and len(gemeldet) // 10 > (len(gemeldet) - len(neu)) // 10:
                print(f"  {len(gemeldet)} von {len(stapel)} fertig und abgelegt", flush=True)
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
               schaetzung_usd: float = 0.03, gpu_ram_mb: float = 0, festpreis: bool = False) -> dict[str, Path]:  # fmt: skip
    """CPU-Arbeit (z. B. der Schnitt) auf einem freien Platz des Pools: Dateien hoch ({Zielpfad: lokale Datei}, nur was fehlt),
    `befehl` ausführen (Pfade unter `/mw/<projekt>/…`), Dateien `runter` nach `ziel/` holen. Liefert {Pfad auf dem Rechner: lokal}.
    `gpu_ram_mb`: Mindest-Grafikspeicher (Klangmodell: 16 GB). Fällt der Rechner aus, läuft der Auftrag einmal auf einem anderen.
    `festpreis`: ein Rechner, den niemand überbieten kann (Schnitt, 4K; bei `stapel_viele` ebenso)."""
    kasse.pruefen(schaetzung_usd)
    tote: set[str] = set()
    for versuch in range(1, VERSUCHE_BEI_AUSFALL + 1):
        rechner = pool.rechner_besorgen(1, projekt, melden=lambda s: print(s, flush=True), gpu_ram_mb=gpu_ram_mb, ohne=tote,
                                        **({"festpreis": True} if festpreis else {}))
        platz = pool.platz_warten(rechner, halt=lambda: False)
        r, t = platz.rechner, time.time()
        try:
            try:
                r.abgleichen({f"/mw/{projekt}/{skript.name}": skript, **hoch})
                res = r.auftrag(befehl, f"/tmp/mw_{projekt}_{platz.nr}.ende", zeitlimit_s)
                if res.returncode != 0:
                    raise MietFehler(f"{projekt}: Befehl gescheitert: {(res.stdout + res.stderr).decode(errors='replace')[-800:]}")
                ziel.mkdir(parents=True, exist_ok=True)
                aus = {}
                for pfad in runter:
                    aus[pfad] = r.holen_datei(pfad, ziel / Path(pfad).name, zeitlimit_s)
                return aus
            except MietFehler as ex:
                if _erreichbar(r):
                    raise  # der Auftrag selbst ist gescheitert: nichts wiederholen
                raise _Ausfall(str(ex)) from ex
        except _Ausfall as ex:
            tote.add(str(r.id))
            pool.ausgefallen(r, str(ex), melden=lambda s: print(s, flush=True))
            if versuch == VERSUCHE_BEI_AUSFALL:
                raise MietFehler(f"{projekt}: {versuch} Rechner nacheinander ausgefallen; zuletzt: {str(ex)[-300:]}") from ex
            print(f"  {projekt}: Rechner {r.id} ausgefallen, der Auftrag läuft noch einmal auf einem anderen", flush=True)
        finally:
            platz.freigeben()
            sek = time.time() - t
            usd = sek / 3600 * r.preis / r.plaetze
            kasse.buchen(projekt, f"cpu {skript.stem}", usd, sek, r.name, r.id)
            if buchen:
                buchen(f"vast {skript.stem}", usd, sek, r.name)
    raise MietFehler(f"{projekt}: kein Ergebnis")  # nicht erreichbar: die Schleife kehrt zurück oder wirft
