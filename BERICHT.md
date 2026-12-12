# Abschlussbericht Mietwerk (YouTube und Reels), 13.12.2026

Auftrag des Nutzers (ZS262): „sauberer Abschlussbericht, bereinige und entschlacke alles und beweise mir das und warum jetzt alles
sauber läuft“. Geschrieben von der YouTube-Sitzung; der Teil der Reels-Sitzung folgt in § R, sobald der Nutzer ihr das Mietwerk
bestätigt hat.

## 1. Was war kaputt
| Problem | Ursache (gemessen) |
|---|---|
| Rendern stand still | Modal-Konto gesperrt (offene Rechnung 10,56 $) |
| Clips scheiterten (15 Szenen, „Aufbau nicht fertig“) | HyperFrames wartet nur 45 s auf den Szenenaufbau; große Szenen brauchen länger |
| Vast-Rechner hingen beim Einrichten | Vast startet bei jeder Anmeldung tmux, Befehle kamen nicht durch |
| Upload dauerte ½ Stunde | Rechner in Vietnam: 0,45 Mbit/s vom Mac (Frankreich: 119 Mbit/s) |
| Szenen warteten aufeinander | HyperFrames rendert je Rechner nur eins zur Zeit (Sperre) |
| Clip 4-mal langsamer | alte Grafikkarte (Tesla P4: 650 s statt 155 s) |
| Jeder Lauf 2–4 Min. Einrichten | jeder Rechner installierte alles neu |
| Zwei Kopien desselben Codes | YouTube und Reels pflegten je ihren Vast-Anschluss |

## 2. Was jetzt anders ist
- **Ein Werkzeug für beide Projekte** (`Projekte/Mietwerk`, eigenes Git, github.com/chatterbotfreakogf/mietwerk). Darin steht nur
  Rechner-Technik, kein Inhalt eines Projekts.
- **Startpaket** `ghcr.io/chatterbotfreakogf/mietwerk:2ef3a6dc053f`: gebaut über GitHub, öffentlich, nur freie Software.
  Ein Rechner ist ohne Einrichten bereit.
- **Gemeinsamer warmer Rechner:** Beide Projekte nutzen dieselben Plätze. Der Hausmeister stoppt nach 30 Min. ohne Arbeit und gibt
  nach 24 h ab. Wird ein gestoppter Rechner gebraucht und kommt er nicht binnen 60 s hoch, wird neu gemietet.
- **Feste Regeln:** nur RTX-30 und neuer, Europa, Zuverlässigkeit ≥ 98 %, bester Preis je Kern, 3-Minuten-Aufbaufrist,
  Parallel-Render, 2 Browser je Szene.
- **Kasse:** gemeinsames Kostenbuch (`~/.mietwerk/kosten.jsonl`) und zusätzlich die Kasse jedes Laufs. Vor jedem Lauf wird
  Schätzung × 1,5 gegen das Guthaben geprüft.
- **Sicherheit:**
  - Die Notbremse (`python -m mietwerk notbremse`) gibt nur Mietwerk-Rechner ab.
  - Tests mieten nie (Sperre).
  - Der Schlüssel liegt in `~/.config/vastai/vast_api_key` (Rechte 600), hat kein Zahlungsrecht und taucht nie im Chat auf.

## 3. Beweise (YouTube, 13.12.)
| Messung | Ergebnis | Ziel |
|---|---|---|
| Kalter Start mit Startpaket | bereit nach **88 s** (vorher 110–228 s) | < 2 Min. ✓ |
| Warmer Start | Szene fertig nach **57 s**, davon 51 s Rendern → **≈ 6 s** Vorlauf, kein neuer Rechner | < 10 s ✓ |
| Szene q001 / q202 / q010 | alle 3 **OK**; q202 in **123 s** (Modal: 155 s) | 100 % ✓ |
| Gleichheit mit Modal | q202 und q001: 1920×1080, 24 fps, gleiche Bildzahl (122 / 100) wie die Modal-Clips | ✓ |
| Kosten der 3 Szenen | **0,27 Cent** + 0,38 Cent Einrichten (Kostenbuch) | — |
| Tests | YouTube-Kopie **533 grün**, Mietwerk **5 grün**, ruff sauber | ✓ |
| Daten von Modal | Puppen 287/287 und Teile 1606/1606 Dateien (18 GB) lokal, Datei für Datei gleich | nichts verloren ✓ |

Clips zum Ansehen: `Youtube/runs/2026-12-10_stockholm_…/konsole/sichtung/mw_kalt/seq/q001|q202/clip.mp4`, `mw_warm/seq/q010/clip.mp4`.

## 4. Was entschlackt wurde (YouTube)
- Eigener Vast-Code entfernt (`vastwerk.py` ist jetzt ein kurzer Anschluss ans Mietwerk; `dreh/vast/einrichten.sh` und
  `dreh/vast/arbeiter.py` gelöscht, stehen im Startpaket bzw. im Mietwerk).
- Alle Render-Aufrufe (Stufe 4 Proben, Stufe 5 Clips, Werkstatt) laufen über **einen** Weg: `drehwerk.mietwerk_an()`.
  Der Modal-Weg bleibt als Rückweg (`RENDER_WEG=modal`), bis alles bewiesen ist.
- Schnitt (Stufe 6): eine Funktion `schneiden_in` für beide Wege, der Mietwerk-Weg lädt nur fehlende Dateien hoch.
- Mac: 41 GB alte Testläufe und Zwischenspeicher gelöscht (Liste `Youtube/docs/AUFRAEUMEN-2026-12-12.md`).

## 5. Was offen bleibt (ehrlich)
- **Schnitt über das Mietwerk: gebaut, aber noch nicht an einem echten Video geprüft.** Erster Beweis ist der Stockholm-Schnitt.
- **Puppen-Export (Blender) und Gegenhören (Stufe 3, eingefroren)** laufen noch über Modal. Fehlt eine Puppe lokal, meldet die
  Pipeline das (kein stiller Ersatz). Der Umbau braucht sein Wort: Stufe 3 ist eingefroren.
- **7 schwere Stockholm-Szenen** (q084 q086 q098 q150 q152 q156 q198): Der Browser startet nicht, auf Modal wie auf Vast.
  Das ist ein Szenenproblem, kein Rechnerproblem; Ursache noch nicht gefunden.
- Die Änderungen liegen in der Kopie `Youtube-uebernahmen`; die Übernahme in den Hauptordner ist ein eigener Schritt.
- Die Modal-Rechnung (10,56 $) ist unabhängig davon offen.

## R. Reels-Sitzung
(folgt)
