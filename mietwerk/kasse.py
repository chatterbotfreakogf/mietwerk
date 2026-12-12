"""Gemeinsames Kostenbuch beider Projekte (`~/.mietwerk/kosten.jsonl`) und Guthabenschutz.

Jeder Eintrag: Zeit, Projekt, Posten, $, Sekunden, Rechner. Vor jedem Lauf: Schätzung × 1,5 muss ins Guthaben passen (Reels-Sitzung,
13.12.: eine feste Schwelle von 0,30 $ hätte bei 0,81 $ Guthaben sofort gestoppt)."""

from __future__ import annotations

import fcntl
import json
import os
import time
from pathlib import Path

ORDNER = Path(os.environ.get("MIETWERK_ORDNER", Path.home() / ".mietwerk"))
SICHERHEIT = 1.5


class GuthabenFehler(RuntimeError):
    pass


def buchen(projekt: str, posten: str, usd: float, sek: float, rechner: str = "") -> float:
    ORDNER.mkdir(parents=True, exist_ok=True)
    eintrag = {"zeit": time.strftime("%Y-%m-%d %H:%M:%S"), "projekt": projekt, "posten": posten, "usd": round(usd, 5),
               "sek": round(sek, 1), "rechner": rechner}  # fmt: skip
    with open(ORDNER / "kosten.jsonl", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(json.dumps(eintrag, ensure_ascii=False) + "\n")
    return usd


def summe(projekt: str | None = None, seit: str = "") -> float:
    pfad = ORDNER / "kosten.jsonl"
    if not pfad.exists():
        return 0.0
    s = 0.0
    for zeile in pfad.read_text().splitlines():
        e = json.loads(zeile)
        if (projekt is None or e["projekt"] == projekt) and e["zeit"] >= seit:
            s += e["usd"]
    return round(s, 4)


def pruefen(schaetzung_usd: float) -> float:
    from .vast import guthaben

    g = guthaben()
    if schaetzung_usd * SICHERHEIT > g:
        raise GuthabenFehler(f"Guthaben {g:.2f} $ reicht nicht für {schaetzung_usd:.2f} $ × {SICHERHEIT} (bitte aufladen)")
    return g
