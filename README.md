# Mietwerk

Gemeinsames Rechner-Werkzeug für die Projekte YouTube und Reels (seit 13.12.2026, Freigabe des Nutzers ZS261):
Rendern auf gemieteten Vast.ai-Rechnern, günstig, schnell, einheitlich. Enthält nur Rechner-Technik, keine Projektdaten.

- `abbild/`: das Startpaket (Docker-Abbild, gebaut von GitHub Actions, `ghcr.io/chatterbotfreakogf/mietwerk`)
- `mietwerk/`: Miete, gemeinsamer warmer Rechner, Verteilen der Arbeit, Kostenbuch, Notbremse

## Rechner gehen immer aus (Totmannschalter, 31.12.2026, YouTube ZS907)

Viermal liefen Rechner stundenlang leer, weil nur der Mac sie abgeben kann (Netz weg, Mac schläft, Hausmeister tot). Seither wacht
jeder Rechner über sich selbst: Der Hausmeister berührt jede Minute auf jedem Rechner des Pools die Datei `/root/.mw_herz`. Bleibt
das `MIETWERK_TOTMANN_S` (Vorgabe 1200 s) aus, gibt sich der Rechner mit seinem eigenen Schlüssel bei Vast ab (`vast.totmann`,
Protokoll auf dem Rechner: `/root/.mw_totmann.log`). Das gilt für beide Projekte, ohne neues Startpaket.

- Folge: Ist der Mac länger als 20 Minuten ohne Netz oder im Ruhezustand, sind die Rechner weg; die Arbeit läuft danach auf neuen weiter
  (fertige Pakete sind gesichert). Längere Frist nur bewusst über `MIETWERK_TOTMANN_S` setzen.
- Beweis am echten Rechner (wenige Cent): `python -m mietwerk totmanntest`.
- `python -m mietwerk stand` zeigt jetzt auch Rechner, die bei Vast laufen, aber in keinem Pool stehen.
- Ein laufender Hausmeister aus einem älteren Stand wird beim nächsten Mieten ersetzt (`pool.HAUSMEISTER_STAND`).
