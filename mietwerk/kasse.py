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


def buchen(projekt: str, posten: str, usd: float, sek: float, rechner: str = "", rechner_id: int | None = None) -> float:
    ORDNER.mkdir(parents=True, exist_ok=True)
    eintrag = {"zeit": time.strftime("%Y-%m-%d %H:%M:%S"), "projekt": projekt, "posten": posten, "usd": round(usd, 5),
               "sek": round(sek, 1), "rechner": rechner, "rechner_id": rechner_id}  # fmt: skip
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


def _anteile(rechner_id: str, mieter: str) -> dict[str, float]:
    """Wer hat einen Rechner wie lange benutzt? Anteile nach den gebuchten Platz-Sekunden (Pakete, CPU-Arbeit, Einrichten) je Projekt
    im Kostenbuch (Reels-Sitzung 13.12.: ein gemeinsam genutzter Pool-Rechner stand ganz beim Mieter). Ohne Buchungen: der Mieter."""
    pfad = ORDNER / "kosten.jsonl"
    sek: dict[str, float] = {}
    if pfad.exists() and rechner_id:
        for zeile in pfad.read_text().splitlines():
            b = json.loads(zeile)
            if str(b.get("rechner_id")) == rechner_id and b["projekt"] != "pool":
                sek[b["projekt"]] = sek.get(b["projekt"], 0.0) + float(b.get("sek") or 0)
    gesamt = sum(sek.values())
    return {p: s / gesamt for p, s in sek.items()} if gesamt > 0 else {mieter: 1.0}


def abrechnung(tage: int = 7) -> dict[str, float]:
    """Die echte Abrechnung von Vast (Rechenzeit, Platte, Download, Upload) je Projekt, nach dem Etikett der Rechner
    (`mietwerk-yt`/`yt-render` → yt, `mietwerk-reel`/`reel-render` → reel). Das Kostenbuch rechnet nur Mietzeit × Stundenpreis und lag
    13.12. rund 20–30 % darunter (Reels-Sitzung); maßgeblich ist diese Abrechnung. Ein gemeinsam genutzter Rechner wird nach Platz-Sekunden geteilt (`_anteile`)."""
    from urllib.parse import quote_plus

    import requests

    from .vast import schluessel

    jetzt = int(time.time())
    q = {"select_filters": {"day": {"gte": jetzt - tage * 86400, "lte": jetzt}}, "latest_first": True, "limit": 100, "format": "table"}
    summen: dict[str, float] = {}
    nach = None
    for _ in range(50):
        args = {**q, **({"after_token": nach} if nach else {})}
        url = "https://console.vast.ai/api/v0/charges/?" + "&".join(f"{k}={quote_plus(v if isinstance(v, str) else json.dumps(v))}" for k, v in args.items())
        j = requests.get(url, headers={"Authorization": f"Bearer {schluessel()}"}, timeout=60).json()
        for e in j.get("results") or []:
            etikett = str((e.get("metadata") or {}).get("label") or "")
            mieter = "yt" if "yt" in etikett else "reel" if "reel" in etikett else etikett or "ohne Etikett"
            rid = str(e.get("source") or "").removeprefix("instance-")
            for projekt, anteil in _anteile(rid, mieter).items():
                summen[projekt] = round(summen.get(projekt, 0.0) + float(e.get("amount") or 0) * anteil, 4)
        nach = j.get("next_token")
        if not nach:
            break
    return summen

