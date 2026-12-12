"""Hausmeister: hält den Pool sparsam (läuft im Hintergrund auf dem Mac, startet von selbst, endet, wenn kein Rechner mehr da ist).

Jede Minute: Rechner mit belegtem Platz gelten als in Arbeit. Ein laufender Rechner ohne Arbeit seit `LEERLAUF_S` (5 Min.) wird
ganz abgegeben (Bereitschaft bis dahin wird als „warm halten“ gebucht; ZS266), ein gestoppter aus älteren Ständen nach `GESTOPPT_S`.
Rechner, die Vast nicht mehr kennt, verschwinden aus dem Pool."""

from __future__ import annotations

import contextlib
import time

from . import kasse, pool
from .vast import MietFehler, Rechner

TAKT_S = 60


def runde() -> int:
    jetzt = time.time()
    with pool._gesperrt() as z:
        eintraege = {k: dict(v) for k, v in z["rechner"].items()}
    for schluessel, d in eintraege.items():
        r = Rechner.aus_daten(d)
        try:
            st = r.status()
        except MietFehler:
            continue
        if not st:
            with pool._gesperrt() as z:
                z["rechner"].pop(schluessel, None)
            continue
        if pool.belegt(r.id, r.plaetze):
            with pool._gesperrt() as z:
                if schluessel in z["rechner"]:
                    z["rechner"][schluessel]["t_letzt"] = jetzt
            continue
        if d.get("status") == "laeuft" and jetzt - d.get("t_letzt", jetzt) > pool.LEERLAUF_S:
            with contextlib.suppress(MietFehler):
                with pool._gesperrt() as z:  # erst aus dem Pool, damit kein Lauf ihn in dieser Sekunde noch nimmt
                    if pool.belegt(r.id, r.plaetze):
                        continue
                    z["rechner"].pop(schluessel, None)
                r.abgeben()
                kasse.buchen("pool", "warm halten", pool.LEERLAUF_S / 3600 * r.preis, pool.LEERLAUF_S, r.name, r.id)
                print(f"{time.strftime('%H:%M')} Rechner {r.id} ({r.name}) abgegeben (Leerlauf)", flush=True)
        elif d.get("status") == "gestoppt" and jetzt - d.get("t_stopp", jetzt) > pool.GESTOPPT_S:
            with contextlib.suppress(MietFehler):
                r.abgeben()
                kasse.buchen("pool", "Platte gestoppt", pool.GESTOPPT_S / 3600 * r.storage_h, pool.GESTOPPT_S, r.name, r.id)
                with pool._gesperrt() as z:
                    z["rechner"].pop(schluessel, None)
                print(f"{time.strftime('%H:%M')} Rechner {r.id} ({r.name}) abgegeben (lange gestoppt)", flush=True)
    return len(pool.zustand()["rechner"])


def main() -> None:
    print(f"{time.strftime('%Y-%m-%d %H:%M')} Hausmeister gestartet", flush=True)
    while True:
        try:
            if runde() == 0:
                print(f"{time.strftime('%H:%M')} kein Rechner mehr im Pool, Hausmeister endet", flush=True)
                (pool.ORDNER / "hausmeister.pid").unlink(missing_ok=True)
                return
        except Exception as e:  # noqa: BLE001  (der Hausmeister läuft weiter)
            print(f"{time.strftime('%H:%M')} Fehler: {e}", flush=True)
        time.sleep(TAKT_S)


if __name__ == "__main__":
    main()
