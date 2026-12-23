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

### 3b. Stockholm Stufe 5 über das Mietwerk (13.12., Lauf ZS263c)
| Messung | Ergebnis |
|---|---|
| Clips | **273 von 278** (vorher 234); alle 22 Tafeln, 17 schwere 3D-Szenen neu |
| Schwere Szenen | mit 1 Browser, 8 Kernen je Szene und langen Fristen: 17 von 22 durch (z. B. q017 in 241 s) |
| Lücken | q084 q086 q098 q152 q198: Hänger vor dem ersten Bild, auf jedem Rechner (Details `Youtube/docs/LAUF-STOCKHOLM-STUFE5-MIETWERK.md`) |
| Kosten des Laufs | höchstens 0,289 $ (Grenze des Nutzers 0,50 $, mit Wächter) |
| Arbeitsende | alle 4 Rechner abgegeben, **0 Rechner** auf dem Konto (16:19), mit der Reels-Sitzung abgesprochen |
| Abrechnung Vast (7 Tage) | yt 0,494 $, reel 0,382 $; Guthaben 10,14 $ |

Gelernt im Lauf und eingebaut: Jede Szene wird sofort abgelegt (ein Abbruch verlor sonst 16er-Blöcke). 1 Browser je Szene.
Modus für schwere Szenen. Ein voller Rechner zählt nicht als frei. Kosten werden nach Nutzung geteilt. Die echte Abrechnung kommt
aus der Vast-Schnittstelle.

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
- **5 schwere Stockholm-Szenen** (q084 q086 q098 q152 q198): Hänger vor dem ersten Bild, auf jedem Rechner und mit jeder Frist.
  Ein Szenenproblem; die Ursache ist noch nicht gefunden (Vorschlag im Laufbericht).
- Die Änderungen liegen in der Kopie `Youtube-uebernahmen`; die Übernahme in den Hauptordner ist ein eigener Schritt.
- Die Modal-Rechnung (10,56 $) ist unabhängig davon offen.

## R. Reels-Sitzung (geschrieben von der Reels-Sitzung, 13.12.2026; Mietwerk vom Nutzer bestätigt: „Mietwerk ist freigegeben, mach mit.“)

### R1. Was war kaputt
- **Modal pausiert** (12.12., Konto `frch4rv-dotcom`, „Workspace is paused“): Der Kisten-Reel-Lauf stand mitten in der Probe der Bilder.
- **Erster eigener Vast-Anschluss** (`vastwerk.py`, 12.12., Kopie aus dem frühen YouTube-Stand), gemessen:
  - 2 von 5 Mieten kamen nicht hoch; Grund bei einer: „docker_build() error writing dockerfile“ (RTX 3070, Vietnam).
  - Die Puppen wurden erst nach Miete und Einrichten geprüft. Der erste Lauf scheiterte daran, die Miete war trotzdem bezahlt.
  - Jeder Aufruf mietete neu (Bühne und Tafel = zwei Rechner, je 1–2 Min. Einrichten).
  - Alte Karte Tesla P4 gewählt (billigster Preis je Kern): rund viermal so langsam wie eine moderne Karte.
- **Clip q016** (großer Wohnraum, Kalender): Mit 2 Browsern scheiterte er dreimal:
  - zweimal „buildReady … weg“ nach der 45-s-Grundfrist von HyperFrames,
  - einmal mit der 3-Minuten-Frist: worker 1 blieb in „session_init“ hängen, worker 0 stand nach Bild 5 still, Zeitlimit 900 s.
- **Ein Aufräumfehler von mir** (12.12.): Ich habe die lokale Puppen-Kopie gelöscht, die Vast braucht. Sie ist zurückgeholt; heute liegen 241 Dateien da, mit Modal verglichen.

### R2. Was jetzt anders ist
- Das Reels-Projekt rendert ohne Schalter über das Mietwerk:
  - `drehwerk.mietwerk_stapel`: Pakete mit Puppen und Schriften nach `/mw/reel/…`, gebucht in die Kasse des Laufs.
  - `_hf_lauf` liest `HF_PUPPEN` und `HF_FONTS`.
  - Ein Clip läuft mit 2 Browsern; schwere Szenen mit `REEL_BROWSER=1`.
  - `RENDER_WEG=modal` holt Modal zurück.
- Der Schnitt (Stufe 6) läuft über `lauf.ausfuehren`: `schnittwerk.ausfuehren` ist von Modal getrennt, der Arbeiter liegt in `dreh/schnitt_arbeiter.py`.
- Anforderungen der Reels-Sitzung, die im Mietwerk umgesetzt sind:
  - Puppen vor der Miete prüfen
  - Grund verworfener Rechner ausgeben
  - Selbsttest mit Zeit
  - Tafeln auf demselben Rechner
  - Schnitt als CPU-Arbeit
  - Guthabenprüfung: Schätzung × 1,5
  - Buchung auch in die Projektkasse
  - ein voller Rechner zählt nicht als bereit (`ad5da13`)

### R3. Beweise (gemessen am Kisten-Reel `2026-12-12_als-paket-nach-australien-1964`)
| Was | Ergebnis |
|---|---|
| Probe q010 (Bühne, 2 Figuren) über das Mietwerk, neuer Rechner | 4 Standbilder, 0 Fehler, 139 s samt Miete (bereit nach 79 s, 22 MB in 3 s hoch) |
| Probe q012 (Tafel, ohne Grafikkarte) über das Mietwerk, warmer Rechner | 3 Standbilder, 0 Fehler, **13 s** |
| Bildvergleich | Standbilder gleich wie die früheren Proben (Szene, Einblendungen, Karte) |
| Clip q016 über das Mietwerk mit 1 Browser | **fertig in 179 s** (mit 2 Browsern dreimal gescheitert, siehe R1) |
| 17 Clips (eigener Anschluss, RTX 3060, 5 zugleich) | 2,2 Cent; Tafel-Clip 0,6 Cent |
| Stufe 5 des Kisten-Reels | 18 von 18 Clips, 0 Lücken; Kasse der Stufe 0,092 $ samt aller Fehlversuche |
| Kostenbuch des Mietwerks, Projekt `reel` | 0,006 $ |
| Tests Reels | 397 grün, darunter `tests/test_render_weg.py` (Standardweg Mietwerk, Puppen vor der Miete, leerer Stapel mietet nichts) |

### R4. Was entschlackt wurde
- Gelöscht: der eigene Vast-Anschluss `pipeline/vastwerk.py` und `pipeline/dreh/vast/` (Arbeiter, Einrichten). Damit gibt es nur einen Weg zu Vast.
- Ebenfalls weg: die direkte Abhängigkeit `requests` und der Proben-Kniff „ein Stapel je Lauf“ (`STAPEL=999`). Den braucht der warme Rechner nicht mehr.
- Auf dem Mac (12.12.):
  - drei Gimli-Sicherungen, die Testbilder der Werkbank von Gimli und Ballon, Zwischenspeicher. Ergebnis: 67 → 80 GB frei.
  - Die fertigen Videos sind vorher Byte für Byte verglichen.
- Doku auf dem Stand: `CLAUDE.md`, `STAND.md`, `HERKUNFT.md`, `docs/UEBERGABE.md`. Commit `22f34d0` im Reels-Git, dazu der Nachtrag mit diesem Bericht.

### R5. Was offen bleibt (ehrlich)
- **Der Schnitt über das Mietwerk** ist gebaut und getestet, ist aber noch nicht echt gelaufen. Erster echter Lauf: nach der Clip-Abnahme des Nutzers.
- **Browser je Szene:** Ob 1 Browser für alle Szenen richtig ist oder nur für schwere, entscheidet ein Vergleich (Tempo gegen Zuverlässigkeit). Bis dahin gilt 2, und schwere Szenen bekommen von Hand 1.
- **Die Rohfiguren** (`reel-teile`, 956 Dateien) liegen vollständig nur auf dem Mac und im alten Modal-Konto. Im neuen Konto sind es 384. Nötig sind sie erst für neue Puppen-Fassungen.
- **Das Kisten-Reel:** Clip-Abnahme durch den Nutzer, Schnitt, Paket, Bewertung.


## Reels-Sitzung 15.12.2026 nachmittags: ein Rechner ohne Grafik im Browser (zur Kenntnis für beide Projekte)
- **Befund:** Auf `RTX 4060 Ti·24K·HU` (Vast-Rechner 66027207, auch schon 66014635 desselben Hosts) meldet HyperFrames „browserGpuMode=hardware
  … no hardware GPU“: Chrome rechnet WebGL in Software (llvmpipe), obwohl `nvidia-smi` die Karte zeigt. Leichte Szenen gehen, schwere
  (Figuren, Feuer, Wald) brauchen dort 15 Minuten und mehr und laufen in die Zeitgrenze (Proben: `Runtime.callFunctionOn timed out`,
  Clips: `capture_streaming stalled`). Auf RTX 3060/3060 Ti/3070/5070 anderer Hosts liefen dieselben Clips in 20–50 s.
- **Umgehung in dieser Sitzung (nichts am Mietwerk geändert):** `MIETWERK_KERNE_JE_PLATZ=12 MIETWERK_SZENEN_JE_RECHNER=1/2`; den kaputten
  Rechner haben wir nicht abgegeben, weil die Youtube-Sitzung gerade einen Platz darauf belegte.
- **Vorschlag (noch nicht gebaut, Abstimmung nötig):** beim Einrichten neben `nvidia-smi` eine WebGL-Probe im Browser; meldet sie Software,
  den Rechner verwerfen. Gemeinsames Werkzeug: nur nach Absprache ändern.
- Zweimal blieb ein neu gemieteter `RTX 3090·28K·SE` 600 s unerreichbar und wurde verworfen (kostet nur Wartezeit).

## YouTube-Sitzung 15.12.2026 abends: Grafik-Prüfung beim Einrichten gebaut (Auftrag des Nutzers ZS517 „fixe die probleme und vermeide sowas in zukunft“)
- **Ursache gemessen:** auf dem Host von `RTX 4060 Ti·24K·HU` (Vast-Maschine 154947, Rechner 66027207 und 66051815) fehlt im Container
  der Grafik-Treiber von NVIDIA (`ldconfig -p` ohne `libEGL_nvidia`, in `/usr/share/glvnd/egl_vendor.d/` nur `50_mesa.json`), obwohl
  `nvidia-smi` die Karte zeigt. Chrome nimmt dann Mesa (llvmpipe). Bei YouTube: 45 von 126 Proben dort in Software, zwei in Zeitüberschreitung (940 s).
- **Gebaut (`pool.py`, Test `test_gesperrte_maschine_wird_nicht_mehr_angeboten`):** nach `nvidia-smi` prüft das Einrichten
  `ldconfig -p | grep -q libEGL_nvidia`. Fehlt er, wird der Rechner verworfen und seine Maschine in `~/.mietwerk/gesperrt.json`
  eingetragen; `angebote` werden vor dem Mieten ohne gesperrte Maschinen gefiltert. Maschine 154947 ist eingetragen.
  Die offenen, nicht von mir stammenden Änderungen (Bandbreite) sind unberührt; der Rest ist additiv.
- Ein Rechner mit Treiber (RTX 3060·16K·ES) bestand die Prüfung sofort; eine WebGL-Probe im Browser wäre noch genauer, kostet aber je Miete einen Browserstart.

## Reels-Sitzung 15.12.2026 abends: Grafikspeicher je Auftrag und zweiter Versuch bei Rechnerausfall (Nutzer: „löse es jetzt ein für allemal“)
- **Anlass (Annie-Reel):** Das Klangmodell (MOSS, `klang_arbeiter.sh` über `ausfuehren`) braucht 16 GB Grafikspeicher. Zweimal kam
  eine RTX 3060 mit 12 GB; beim ersten Mal lief jeder Klang in „FEHLER Speicher“ und der Auftrag endete ohne Datei, aber ohne Fehler.
  Dazu brach einmal mitten im Auftrag die Verbindung weg („Connection … closed by remote host“): der ganze Auftrag war verloren.
- **Gebaut (additiv, Vorgaben wie bisher):** `rechner_besorgen(..., gpu_ram_mb=0, ohne=None)` überspringt Pool-Rechner mit zu wenig
  Grafikspeicher und filtert Angebote danach; `ohne` schließt eben ausgefallene Rechner aus. `pool.ausgefallen(r, grund)` nimmt
  einen Rechner aus dem Pool und gibt ihn ab. `lauf.ausfuehren(..., gpu_ram_mb=0)` und `lauf.stapel_viele`: scheitert etwas, wird der
  Rechner dreimal gefragt („echo bereit“); antwortet er nicht, ist er ausgefallen, wird abgegeben, und Auftrag bzw. Paket laufen
  **einmal** auf einem anderen Rechner (`VERSUCHE_BEI_AUSFALL = 2`). Scheitert die Arbeit auf einem erreichbaren Rechner, wird nichts
  wiederholt. Ohne Ersatzrechner gelten die übrigen Pakete als gescheitert, statt ewig zu warten. Tests:
  `test_auftrag_bekommt_genug_grafikspeicher`, `test_ausgefallener_rechner_auftrag_laeuft_auf_anderem`,
  `test_paket_laeuft_nach_ausfall_auf_anderem_rechner`. Die Grafik-Prüfung und Sperrliste der YouTube-Sitzung bleiben unverändert.

## YouTube-Sitzung 20.12.2026: Abriss der Verbindung kostet keine Szene mehr
- **Anlass:** „Connection reset by peer“ ließ 33 von 166 Szenen scheitern, obwohl die Rechner erreichbar waren und weiterrechneten.
- **Gebaut (additiv):** `Rechner.ssh_sicher` (Wiederholung bei Code 255), `Rechner.auftrag` (Marke je Auftrag, nach Abriss auf das Ergebnis warten),
  `holen_datei` lädt ab der Abbruchstelle weiter, `hoch` packt erst aus, wenn alles angekommen ist. Vier neue Tests, jeweils mit Gegenprobe.

## Sparhebel (21.12.)
Anlass: Die Reels-Sitzung baut 20 Reels mit bis zu 20 gleichzeitigen Sitzungen. Abgestimmt mit der YouTube-Sitzung (Plan dort:
`Youtube/docs/KOSTEN-VAST.md`; Befund: 91 % der Kosten sind Mietzeit, rund zwei Drittel davon Leerlauf). Plan der Reels:
`Reels Projekt/docs/MASTERPLAN-20-REELS.md`, Abschnitt 7.

**1. Gemeinsame Obergrenze der Rechner (gebaut, `mietwerk/pool.py`).**
- Bisher galt `HOECHSTENS` (`MIETWERK_RECHNER_MAX`, 4) je Aufruf von `rechner_besorgen`: 20 Prozesse hätten bis zu 80 Rechner mieten können.
- Jetzt zählt `_belegt` unter der Pool-Sperre alle Rechner mit Status „laeuft“ oder „startet“ sowie die Reservierungen (`pool.json` → `reserviert`).
  Vor jedem `Rechner.mieten` reserviert `_reservieren` einen Platz. Der echte Eintrag (mit Feld `projekt`) ersetzt die Reservierung.
  Scheitert das Mieten, ist sie sofort frei; scheitert die Prüfung danach, wird der Eintrag wie bisher entfernt. Verwaiste Reservierungen verfallen nach `RESERVIERUNG_S` = 900 s.
- Ist die Grenze erreicht, arbeitet `_besorgen` mit laufenden, vollen Rechnern (`platz_warten` wartet auf einen Platz).
  Ohne solche Rechner prüft `rechner_besorgen` alle `GRENZE_TAKT_S` = 15 s neu, höchstens `MIETWERK_GRENZE_WARTEN_S` (1800 s).
  Im Protokoll steht dann: „Grenze 8 erreicht, warte auf Platz (n/8, davon youtube x, reel y)“ (`grenze_text`).
- Schalter: `MIETWERK_RECHNER_GESAMT` (Standard 8, über alle Prozesse und Projekte), `MIETWERK_RECHNER_PROJEKT` (Standard 0 = wie GESAMT; die Reels-Welle setzt 6),
  `MIETWERK_GRENZE_WARTEN_S` (1800). Alte Einträge ohne `projekt` zählen nur zur Gesamtgrenze.
- Tests: `test_obergrenze_mietet_nicht_ueber_gesamt`, `test_obergrenze_je_projekt_und_reservierung`, `test_verwaiste_reservierung_verfaellt`,
  `test_abgelehnter_rechner_gibt_reservierung_frei`, `test_grenze_wartet_mit_meldung`. Danach `uv run pytest -q`: 21 grün.
  Die 4 ruff-Meldungen PLW1510 stammen aus dem älteren, offenen Arbeitsstand.

**2. Schnitte vermischen sich nicht mehr (gebaut im Reels-Projekt, keine Änderung am Mietwerk).** Ursache war der feste Arbeitsordner
`/mw/reel/schnitt/` in `Reels Projekt/pipeline/06_schnitt.py`. Jetzt gilt `/mw/reel/schnitt/<lauf>/`; die Marke `/tmp/mw_<projekt>_<platz>.ende` war ohnehin je Platz eindeutig.

**3. Proben nur für geänderte Szenen (Fingerabdruck): geplant, noch nicht gebaut.** Bedingungen der YouTube-Sitzung: Der Schlüssel umfasst
das ganze Paket (alle Dateien, Figuren, Schalter, Modul-Code, Rahmen-Version), die Ablage ist je Projekt getrennt, `MIETWERK_PROBEN_CACHE=0`
schaltet ihn ab, und ein Test zeigt, dass eine geänderte Datei die Probe neu auslöst.

**Messwerte:** vorher (Reels, `abrechnung` bis 21.12.): 7,07 $ für rund 25 Reels, etwa 0,28 $ je Reel; Pool-Anteil gesamt 4,68 $.
Nachher: wird nach der ersten Welle der 20 Reels eingetragen (Rechnerstunden, $, Leerlauf-Anteil).

## YouTube-Sitzung 23.12.2026: Ausfälle kosten keine fertige Arbeit mehr (ZS836, ZS840)
- **Anlass:** Sechs überbotene Rechner in einer Stunde; Pakete galten nach dem zweiten Ausfall als gescheitert, ein Lauf hing ohne Rechner,
  Hochladen auf einen Rechner hielt alle anderen an, zwei verwaiste Mieten liefen Tage leer.
- **Gebaut:** Ersatz oder klares Ende statt Hängen, fünf Versuche je Paket, Sperre je Rechner statt gemeinsam, Zeile „x von y fertig und abgelegt“,
  Übertragungen setzen nach Abriss fort und prüfen die Prüfsumme, langsame oder überlastete Rechner werden 24 h gesperrt, der Hausmeister gibt
  verwaiste Rechner mit eigenem Etikett ab. Tests `tests/test_zuverlaessig.py`, am alten Stand rot.
- **Schalter `festpreis`** (`stapel_viele`, `ausfuehren`): Rechner, die niemand überbieten kann. Vorgabe aus; YouTube schaltet ihn ein, für Reels bleibt es beim Gebot.
- **Echter Lauf:** drei Clips in 79 s zum Festpreis, rund 0,01 $.
