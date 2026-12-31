"""Befehle: `uv run --project <Mietwerk> python -m mietwerk stand | kosten | abrechnung | angebote | notbremse | totmanntest`."""

import sys
import time

from . import kasse, pool
from .vast import angebote, guthaben, plaetze


def totmanntest(frist: int = 120) -> None:
    """Beweis des Totmannschalters am echten Rechner (wenige Cent): mieten mit kurzer Frist, ohne Pool. Solange der Herzschlag kommt, bleibt
    er (länger als die Frist); bleibt er aus, muss der Rechner von selbst aus der Liste bei Vast verschwinden. Sonst wird er hier abgegeben."""
    from .vast import MietFehler, Rechner, api, ssh_schluessel

    marke = f"{pool.MARKE}-totmanntest-{time.time_ns() // 1000 % 10**10}"
    r, da = None, lambda: [i for i in api("GET", "/instances/?owner=me").get("instances") or [] if i.get("label") == marke]
    try:
        for o in pool.ohne_gesperrte(angebote(festpreis=True))[:4]:
            try:
                r = Rechner.mieten(o, marke, ssh_schluessel(), totmann_s=frist)
                print(f"gemietet: {r.id} {r.name}, {r.preis:.3f} $/h, Frist {frist} s", flush=True)
                r.warten()
                break
            except MietFehler as e:
                print(f"  verworfen: {str(e)[:160]}", flush=True)
                if r:
                    r.abgeben()
                r = None
        if not r:
            raise SystemExit("kein Rechner für den Test bekommen")
        t0 = time.time()
        while time.time() - t0 < frist + 60:  # Teil 1: mit Herzschlag bleibt er über die Frist hinaus
            print(f"  Herzschlag nach {time.time() - t0:.0f} s: {'angenommen' if r.herzschlag() else 'NICHT angenommen'}", flush=True)
            time.sleep(25)
        print(r.ssh("cat /root/.mw_totmann.log", 30, still=True).stdout.decode(errors="replace").strip(), flush=True)
        if not da():
            raise SystemExit("FEHLER: Rechner trotz Herzschlag verschwunden")
        print(f"Teil 1 bestanden: nach {time.time() - t0:.0f} s mit Herzschlag noch da. Jetzt kein Herzschlag mehr …", flush=True)
        t1 = time.time()
        while time.time() - t1 < frist + 240:  # Teil 2: ohne Herzschlag gibt er sich selbst ab
            time.sleep(15)
            if not da():
                print(f"Teil 2 bestanden: {time.time() - t1:.0f} s nach dem letzten Herzschlag von selbst abgegeben (Frist {frist} s).")
                r = None
                return
            print(f"  {time.time() - t1:.0f} s ohne Herzschlag: noch da", flush=True)
        print("FEHLER: Rechner hat sich nicht selbst abgegeben. Protokoll:")
        print(r.ssh("cat /root/.mw_totmann.log", 30, still=True).stdout.decode(errors="replace").strip())
    finally:
        if r:
            r.abgeben()
            print(f"Rechner {r.id} von Hand abgegeben")
        print(f"bei Vast mit diesem Etikett: {len(da())} Rechner")


def main() -> None:
    befehl = sys.argv[1] if len(sys.argv) > 1 else "stand"
    if befehl == "stand":
        z = pool.zustand()
        print(f"Guthaben: {guthaben():.2f} $")
        for d in z["rechner"].values():
            leer = (time.time() - d.get("t_letzt", time.time())) / 60
            print(f"  {d['id']} {d['name']} {d.get('status')} · {d['preis']:.3f} $/h · ohne Arbeit seit {leer:.0f} Min.")
        if not z["rechner"]:
            print("  kein Rechner im Pool")
        # Der Pool ist nie der Beleg (29.–31.12.: „kein Rechner im Pool“, bei Vast liefen zwei): immer auch die Liste bei Vast zeigen.
        auf_vast = pool._eigene_auf_vast()
        for i in auf_vast:
            if str(i["id"]) not in z["rechner"]:
                alter = (time.time() - float(i.get("start_date") or time.time())) / 3600
                print(f"  ACHTUNG, bei Vast, aber in keinem Pool: {i['id']} {i.get('label')} {i.get('gpu_name')} {i.get('actual_status')} · "
                      f"{float(i.get('dph_total') or 0):.3f} $/h · seit {alter:.1f} h")
        print(f"  bei Vast mit unserem Etikett: {len(auf_vast)} Rechner")
    elif befehl == "kosten":
        heute = time.strftime("%Y-%m-%d")
        for p in ("yt", "reel", "pool"):
            print(f"{p}: heute {kasse.summe(p, heute):.3f} $, gesamt {kasse.summe(p):.3f} $")
    elif befehl == "abrechnung":  # die echte Abrechnung von Vast (maßgeblich), letzte 7 Tage
        for p, usd in sorted(kasse.abrechnung().items()):
            print(f"{p}: {usd:.3f} $")
    elif befehl == "angebote":
        for o in angebote()[:15]:
            print(f"{o['preis']:.3f} $/h  {o['gpu_name']:<12} {o['cpu_cores_effective']:>4.0f} Kerne  {plaetze(o['cpu_cores_effective'], o['gpu_ram'])} Plätze  {o.get('geolocation')}")
    elif befehl == "totmanntest":
        totmanntest()
    elif befehl == "notbremse":
        print(f"{pool.notbremse()} Rechner abgegeben")
    else:
        print(__doc__)


main()
