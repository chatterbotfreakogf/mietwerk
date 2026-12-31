"""Hausmeister: hält den Pool sparsam (läuft im Hintergrund auf dem Mac, startet von selbst, endet, wenn kein Rechner mehr da ist).

Jede Minute: Rechner mit belegtem Platz gelten als in Arbeit. Ein laufender Rechner ohne Arbeit seit `LEERLAUF_S` (5 Min.) wird
ganz abgegeben (Bereitschaft bis dahin wird als „warm halten“ gebucht; ZS266), ein gestoppter aus älteren Ständen nach `GESTOPPT_S`.
Rechner, die Vast nicht mehr kennt, verschwinden aus dem Pool. Umgekehrt werden Rechner mit unserem Etikett, die in keinem Pool stehen,
nach `pool.VERWAIST_S` abgegeben (23.12.: verwaiste liefen bis zu 15,9 h unbemerkt); vorher endet der Hausmeister nicht.

Herzschlag (ZS907, 31.12.): Jede Runde berührt er auf jedem Rechner des Pools die Datei `vast.HERZ`. Bleibt das aus (Netz weg, Mac
schläft, Hausmeister tot, Rechner steht in keinem Pool), gibt sich der Rechner nach `vast.TOTMANN_S` selbst ab (`vast.totmann`)."""

from __future__ import annotations

import contextlib
import time
from concurrent.futures import ThreadPoolExecutor

from . import kasse, pool
from .vast import MietFehler, Rechner

TAKT_S = 60


def herzschlag(eintraege: dict) -> int:
    """Lebenszeichen an alle laufenden Rechner des Pools, gleichzeitig (ein unerreichbarer hält die anderen nicht auf). Hängt nicht an
    der Auskunft von Vast: antwortet nur Vast nicht, leben die Rechner weiter. Liefert, wie viele es angenommen haben."""
    rechner = [Rechner.aus_daten(d) for d in eintraege.values() if d.get("host") and d.get("status") in ("laeuft", "startet")]
    if not rechner:
        return 0
    with ThreadPoolExecutor(max_workers=min(8, len(rechner))) as ex:
        return sum(ex.map(lambda r: r.herzschlag(), rechner))


def runde() -> int:
    jetzt = time.time()
    with pool._gesperrt() as z:
        eintraege = {k: dict(v) for k, v in z["rechner"].items()}
    herzschlag(eintraege)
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
        if pool.belegt(r.id, r.plaetze) or pool.gehalten(d):
            with pool._gesperrt() as z:
                if schluessel in z["rechner"]:
                    z["rechner"][schluessel]["t_letzt"] = jetzt
            continue
        if d.get("status") == "startet" and jetzt - d.get("t_start", jetzt) > pool.VERWAIST_S:  # der Lauf, der ihn mietete, ist tot
            with contextlib.suppress(MietFehler):
                r.abgeben()
                with pool._gesperrt() as z:
                    z["rechner"].pop(schluessel, None)
                print(f"{time.strftime('%H:%M')} Rechner {r.id} ({r.name}) abgegeben (beim Start liegen geblieben)", flush=True)
        elif d.get("status") == "laeuft" and jetzt - d.get("t_letzt", jetzt) > pool.LEERLAUF_S:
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
    try:
        offen = pool.verwaiste_abgeben(melden=lambda s: print(f"{time.strftime('%H:%M')}{s}", flush=True))
    except MietFehler as e:  # ohne Auskunft von Vast nicht enden, sonst sieht niemand mehr nach
        print(f"{time.strftime('%H:%M')} Vast antwortet nicht: {str(e)[:120]}", flush=True)
        offen = 1
    return len(pool.zustand()["rechner"]) + offen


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
