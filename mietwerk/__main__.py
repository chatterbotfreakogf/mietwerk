"""Befehle: `uv run --project <Mietwerk> python -m mietwerk stand | kosten | abrechnung | angebote | notbremse`."""

import sys
import time

from . import kasse, pool
from .vast import angebote, guthaben, plaetze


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
    elif befehl == "notbremse":
        print(f"{pool.notbremse()} Rechner abgegeben")
    else:
        print(__doc__)


main()
