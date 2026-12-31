"""Vast.ai: Schlüssel, Schnittstelle, Angebote, ein gemieteter Rechner (Herkunft: `vastwerk.py` der YouTube-Kopie, 13.12.2026,
mit den Messungen beider Projekte: tmux aus, Rechner in der Nähe, moderne Karten, Parallel-Render, verworfene Rechner mit Grund).

Der Mac rendert nie: er schickt nur Dateien und holt Ergebnisse. Schlüssel nie ausgeben."""

from __future__ import annotations

import base64
import hashlib
import io
import os
import shlex
import subprocess
import tarfile
import time
import uuid
from pathlib import Path

import requests

API = "https://console.vast.ai/api/v0"
WURZEL = Path(__file__).resolve().parents[1]
SSH_KEY = Path.home() / ".ssh/vast_mietwerk"
REGISTRY = "ghcr.io/chatterbotfreakogf/mietwerk"
# 13.12. gemessen: Upload vom Mac nach Vietnam 0,45 Mbit/s, nach Frankreich 119 Mbit/s → Rechner in der Nähe
NAH = {"DE", "AT", "CH", "NL", "BE", "LU", "FR", "DK", "PL", "CZ", "SK", "HU", "SI", "HR", "IT", "ES", "PT", "SE", "NO", "FI", "EE", "LV", "LT", "IE", "GB", "RO", "BG", "GR", "RS", "MK", "AL", "BA", "ME", "IS"}
HOECHSTPREIS = float(os.environ.get("MIETWERK_HOECHSTPREIS", "0.45"))  # $/h je Rechner
# Bandbreite (13.12.2026, Nutzer der Reels-Sitzung: „keine Download- und Upload-Kosten“; mit YouTube abgestimmt): höchstens
# BANDBREITE_MAX $/GB; gibt es so kein Angebot, gilt mit Hinweis im Log der Notweg bis BANDBREITE_NOT (vorher: 0,02 für alle).
BANDBREITE_MAX = float(os.environ.get("MIETWERK_BANDBREITE_MAX", "0.005"))
BANDBREITE_NOT = 0.02
GB_JE_MIETE = 5.0  # erwarteter Download je neuem Rechner (Startpaket, Puppen; gemessen 13.12.: 4,6 GB) für den Vergleich der Angebote
# 21.12.2026 (YouTube ZS709/ZS710, Messung `Youtube/docs/KOSTEN-VAST.md`): ⅔ der Vast-Rechnung war Leerlauf, Mietzeit 91 %.
# Unterbrechbare Rechner (Gebot) kosten 35–58 % weniger; wird ein Rechner überboten, pausiert er, die Arbeit läuft über
# `lauf._erreichbar` auf einem anderen weiter. Gebot = Mindestgebot × GEBOT_AUFSCHLAG (etwas darüber, damit nicht jeder überbietet).
UNTERBRECHBAR = os.environ.get("MIETWERK_UNTERBRECHBAR", "1") == "1"
GEBOT_AUFSCHLAG = float(os.environ.get("MIETWERK_GEBOT_AUFSCHLAG", "1.25"))
# Gemessene Bilder/s je Clip (Median, YouTube-Läufe 15.–17.12., 3D-Szenen im Browser). Gewählt wird nach Preis je Leistung;
# unbekannte Karten zählen nach Kernen (Kerne / 4 ≈ Bilder/s, vorsichtig). Nach neuen Läufen nachführen.
LEISTUNG = {"RTX 4080S": 9.5, "RTX 5060 Ti": 7.7, "RTX 3070": 7.3, "RTX 5070": 4.8, "RTX 3090": 4.7, "RTX 4060 Ti": 4.6,
            "RTX 3080": 3.9, "RTX A4000": 3.7, "RTX 4070": 2.9}  # fmt: skip


def leistung(o: dict) -> float:
    return LEISTUNG.get(str(o.get("gpu_name") or ""), max(float(o.get("cpu_cores_effective") or 0) / 4, 1.0))


KERNE_JE_PLATZ = int(os.environ.get("MIETWERK_KERNE_JE_PLATZ", "4"))  # eine Szene mit 1 Browser (13.12.: mit 2 Browsern hingen große Szenen, Reels q016); schwere Szenen: mehr
STARTFRIST_S = 600
PAKET_B = 64_000_000  # Hochladen in Paketen dieser Größe: reißt die Leitung, geht nur das laufende Paket verloren (23.12.: 1,9 GB von vorn)
ABRISS_PAUSEN_S = (3, 10, 25)  # so lange warten, bevor nach einem Abriss der Verbindung neu verbunden wird


class MietFehler(RuntimeError):
    pass


# ================================================================ Totmannschalter
# YouTube ZS907 (31.12.2026): „Mietrechner müssen immer ausgehen und nicht mein Guthaben verbrennen“. Viermal (23., 27., 30., 31.12.) liefen
# Rechner 10 bis 55 Stunden leer, weil nur der Mac sie abgeben kann: Netz weg, Mac schläft oder der Hausmeister ist tot, und niemand
# sieht mehr nach. Darum wacht jeder Rechner über sich selbst: Kommt `TOTMANN_S` lang kein Herzschlag vom Mac (der Hausmeister berührt
# jede Minute `HERZ`), gibt er sich mit seinem eigenen Schlüssel (`CONTAINER_API_KEY`, gilt nur für ihn) bei Vast ab; geht das nicht,
# hält er sich an. Bewiesen am echten Rechner: `python -m mietwerk totmanntest`.
TOTMANN_S = int(os.environ.get("MIETWERK_TOTMANN_S", "1200"))
HERZ = "/root/.mw_herz"
_TOTMANN = """import os, time, urllib.request
def env(n):
    v = os.environ.get(n, "")
    if not v:
        try:
            for z in open("/proc/1/environ", "rb").read().split(b"\\0"):
                if z.startswith(n.encode() + b"="):
                    v = z.split(b"=", 1)[1].decode()
        except OSError:
            pass
    return v
K, I, F, H = env("CONTAINER_API_KEY"), env("CONTAINER_ID"), @FRIST@, "@HERZ@"
def sag(*a):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)
def ruf(m, d):
    q = urllib.request.Request("@API@/instances/" + I + "/", data=d, method=m,
                               headers={"Authorization": "Bearer " + K, "Content-Type": "application/json", "User-Agent": "mietwerk-totmann"})
    return urllib.request.urlopen(q, timeout=30).read()[:200]
sag("Totmann wacht: Frist", F, "s, Rechner", I or "?", "Schluessel", "da" if K else "FEHLT")
while True:
    time.sleep(20)
    try:
        alt = time.time() - os.path.getmtime(H)
    except OSError:
        alt = F + 1
    if alt <= F:
        continue
    sag("kein Herzschlag seit", int(alt), "s: abgeben")
    for m, d in (("DELETE", b"{}"), ("PUT", b'{"state": "stopped"}')):
        try:
            sag(m, ruf(m, d))
            break
        except Exception as e:
            sag(m, "ging nicht:", e)
    time.sleep(40)
"""


def totmann(frist: int | None = None) -> str:
    """Shell-Zeile für `onstart`: Herzschlag-Datei anlegen und den Wächter im Hintergrund starten (Protokoll `/root/.mw_totmann.log`).
    Der Wächter kommt als base64 mit, damit er ohne neues Startpaket auf jedem Rechner läuft; er braucht nur python3."""
    code = _TOTMANN.replace("@FRIST@", str(int(frist or TOTMANN_S))).replace("@HERZ@", HERZ).replace("@API@", API)
    b64 = base64.b64encode(code.encode()).decode()
    return f"touch {HERZ}; echo {b64} | base64 -d > /root/.mw_totmann.py; (nohup python3 /root/.mw_totmann.py > /root/.mw_totmann.log 2>&1 &)"


# ================================================================ Schnittstelle
def schluessel() -> str:
    if k := os.environ.get("VAST_API_KEY"):
        return k
    datei = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "vastai/vast_api_key"
    if datei.exists() and (k := datei.read_text().strip()):
        return k
    raise MietFehler("Vast-Schlüssel fehlt (~/.config/vastai/vast_api_key)")


def api(methode: str, pfad: str, json_: dict | None = None, oeffentlich: bool = False) -> dict:
    kopf = {} if oeffentlich else {"Authorization": f"Bearer {schluessel()}"}
    for versuch in range(4):
        try:
            r = requests.request(methode, API + pfad, json=json_, headers=kopf, timeout=60)
        except requests.RequestException as e:
            if versuch == 3:
                raise MietFehler(f"Vast {methode} {pfad}: keine Verbindung ({type(e).__name__})") from e
            time.sleep(5 * (versuch + 1))
            continue
        if r.status_code == 429 and versuch < 3:
            time.sleep(5 * (versuch + 1))
            continue
        if r.status_code >= 400:
            raise MietFehler(f"Vast {methode} {pfad}: HTTP {r.status_code} {r.text[:300]}")
        return r.json() if r.text.strip() else {}
    raise MietFehler(f"Vast {methode} {pfad}: keine Antwort")


def guthaben() -> float:
    return float(api("GET", "/users/current/").get("credit") or 0.0)


def abbild() -> str:
    """Name des Startpakets: dieselbe Marke wie im Bau auf GitHub (`.github/workflows/abbild.yml`, Prüfsumme über `abbild/`)."""
    zeilen = []
    for p in sorted(str(x.relative_to(WURZEL)) for x in (WURZEL / "abbild").rglob("*") if x.is_file()):
        zeilen.append(f"{hashlib.sha256((WURZEL / p).read_bytes()).hexdigest()}  {p}\n")
    return f"{REGISTRY}:{hashlib.sha256(''.join(zeilen).encode()).hexdigest()[:12]}"


# ================================================================ Angebote
def angebote(min_kerne: int = 16, welt: bool = False, bandbreite_max: float | None = None, festpreis: bool = False) -> list[dict]:
    """Moderne Karten (ab RTX 30, `compute_cap` ≥ 8.6; Tesla P4 war 13.12. viermal langsamer), zuverlässig, schnelles Netz,
    nach Preis je Kern (Engpass ist der Aufbau im Browser). Die Bandbreite zählt mit: Preis je Stunde plus erwarteter Download
    (`GB_JE_MIETE`) × Preis je GB, damit bei gleichem Preis je Kern ein Rechner ohne Bandbreitenkosten vorne liegt.
    `festpreis`: Rechner, die niemand überbieten kann (Schnitt, 4K); sonst gilt `UNTERBRECHBAR`."""
    gebot = UNTERBRECHBAR and not festpreis
    bb = BANDBREITE_MAX if bandbreite_max is None else bandbreite_max
    q = {"verified": {"eq": True}, "external": {"eq": False}, "rentable": {"eq": True}, "rented": {"eq": False},
         "num_gpus": {"eq": 1}, "reliability2": {"gte": 0.98}, "cpu_cores_effective": {"gte": min_kerne}, "cpu_ram": {"gte": 31000},
         "gpu_ram": {"gte": 7500}, "compute_cap": {"gte": 860}, "inet_down": {"gte": 300}, "inet_up": {"gte": 200},
         "disk_space": {"gte": 40}, "inet_up_cost": {"lte": bb}, "inet_down_cost": {"lte": bb}, "dph_total": {"lte": HOECHSTPREIS},
         "order": [["dph_total", "asc"]], "type": "bid" if gebot else "on-demand", "limit": 400, "allocated_storage": 40}  # fmt: skip
    if gebot:
        q.pop("dph_total")  # beim Gebot zählt das Mindestgebot, geprüft unten
    aus = []
    for o in api("POST", "/bundles/", q, oeffentlich=True).get("offers", []):
        land = (o.get("geolocation") or "").strip()[-2:]
        if land == "CN" or (not welt and land not in NAH):
            continue
        if gebot and o.get("min_bid"):
            o["gebot"] = round(float(o["min_bid"]) * GEBOT_AUFSCHLAG, 4)
            # In der Gebots-Suche ist `dph_total` schon Mindestgebot + Platte (21.12.2026), kein Festpreis: Bezahlt wird Gebot + Platte.
            o["preis"] = round(o["gebot"] + max(float(o["dph_total"]) - float(o["min_bid"]), 0.0), 4)
        else:
            o["preis"] = float(o["dph_total"])
        if o["preis"] > HOECHSTPREIS:
            continue
        aus.append(o)
    netz = lambda o: GB_JE_MIETE * (float(o.get("inet_down_cost") or 0) + 0.1 * float(o.get("inet_up_cost") or 0))
    aus.sort(key=lambda o: ((o["preis"] + netz(o)) / (leistung(o) * plaetze(o["cpu_cores_effective"], o.get("gpu_ram") or 0)), netz(o)))
    return aus


def plaetze(kerne: float, gpu_ram_mb: float) -> int:
    return max(1, min(int(kerne) // KERNE_JE_PLATZ, int(gpu_ram_mb // 1024)))


def ssh_schluessel() -> str:
    if not SSH_KEY.exists():
        SSH_KEY.parent.mkdir(mode=0o700, exist_ok=True)
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "mietwerk", "-f", str(SSH_KEY)], check=True, timeout=30)
    pub = SSH_KEY.with_suffix(".pub").read_text().strip()
    vorhanden = api("GET", "/ssh/")
    liste = vorhanden if isinstance(vorhanden, list) else vorhanden.get("keys") or vorhanden.get("ssh_keys") or []
    if not any(pub.split()[1] in (k.get("public_key") or k.get("ssh_key") or "") for k in liste):
        api("POST", "/ssh/", {"ssh_key": pub})
    return pub


# ================================================================ ein Rechner
class Rechner:
    """Ein gemieteter Rechner. Zustand für den Pool: `daten()`/`aus_daten()`."""

    def __init__(self, id_: int, name: str, preis: float, kerne: float, gpu_ram_mb: float, host: str = "", port: int = 0,
                 storage_h: float = 0.0, fest: bool = False):  # fmt: skip
        self.id, self.name, self.preis, self.kerne, self.gpu_ram_mb = id_, name, preis, kerne, gpu_ram_mb
        self.host, self.port, self.storage_h = host, port, storage_h
        self.fest = fest  # Festpreis: kann nicht überboten werden
        self.plaetze = plaetze(kerne, gpu_ram_mb)

    def daten(self) -> dict:
        return {"id": self.id, "name": self.name, "preis": self.preis, "kerne": self.kerne, "gpu_ram_mb": self.gpu_ram_mb,
                "host": self.host, "port": self.port, "storage_h": self.storage_h, "fest": self.fest}  # fmt: skip

    @classmethod
    def aus_daten(cls, d: dict) -> Rechner:
        return cls(d["id"], d["name"], d["preis"], d["kerne"], d["gpu_ram_mb"], d.get("host", ""), d.get("port", 0), d.get("storage_h", 0.0),
                   bool(d.get("fest")))

    @classmethod
    def mieten(cls, o: dict, marke: str, pub: str, totmann_s: int | None = None) -> Rechner:
        name = f"{o['gpu_name']}·{int(o['cpu_cores_effective'])}K·{(o.get('geolocation') or '?')[-2:]}"
        anfrage = {"client_id": "me", "image": abbild(), "disk": 40, "label": marke, "runtype": "ssh_direc ssh_proxy",
                   "env": {"NVIDIA_DRIVER_CAPABILITIES": "all"},
                   "onstart": f"touch /root/.no_auto_tmux; mkdir -p /root/.ssh && echo {shlex.quote(pub)} >> /root/.ssh/authorized_keys; {totmann(totmann_s)}"}  # fmt: skip
        if o.get("gebot"):  # nur in der Gebots-Suche gesetzt; ohne `price` gilt der Festpreis (bis 21.12.2026 ging das Gebot nie mit)
            anfrage["price"] = o["gebot"]
        r = api("PUT", f"/asks/{o['id']}/", anfrage)
        if not r.get("success") or not r.get("new_contract"):
            raise MietFehler(f"Miete abgelehnt: {str(r)[:200]}")
        storage_h = float(o.get("storage_cost") or 0) * 40 / 730  # $/GB/Monat × 40 GB → $/h, auch gestoppt
        return cls(int(r["new_contract"]), name, o["preis"], o["cpu_cores_effective"], o["gpu_ram"], storage_h=storage_h, fest=not o.get("gebot"))

    def status(self) -> dict:
        return api("GET", f"/instances/{self.id}/?owner=me").get("instances") or {}

    def warten(self, frist: int = STARTFRIST_S) -> None:
        ende = time.time() + frist
        while time.time() < ende:
            i = self.status()
            if i.get("actual_status") == "running":
                ports = (i.get("ports") or {}).get("22/tcp") or []
                if i.get("public_ipaddr") and ports:
                    self.host, self.port = i["public_ipaddr"].strip(), int(ports[0]["HostPort"])
                elif i.get("ssh_host"):
                    self.host, self.port = i["ssh_host"], int(i["ssh_port"])
                if self.host and b"bereit" in self.ssh("echo bereit", 30, still=True).stdout:
                    return
            elif i.get("actual_status") in ("exited", "offline") and i.get("intended_status") == "stopped" and time.time() > ende - frist + 40:
                raise MietFehler("von Vast angehalten (überboten oder vom Vermieter gebraucht)")  # wird nicht mehr: nicht die ganze Frist warten
            elif i.get("actual_status") in ("exited", "offline") and i.get("intended_status") == "running" and time.time() > ende - frist + 120:
                raise MietFehler(f"startet nicht ({i.get('actual_status')}, {str(i.get('status_msg'))[:160]})")
            time.sleep(8)
        raise MietFehler(f"nach {frist} s nicht erreichbar")

    def stoppen(self) -> None:
        api("PUT", f"/instances/{self.id}/", {"state": "stopped"})

    def wecken(self) -> None:
        api("PUT", f"/instances/{self.id}/", {"state": "running"})

    def herzschlag(self) -> bool:
        """Lebenszeichen für den Totmannschalter auf dem Rechner (`totmann`); ohne es gibt er sich nach `TOTMANN_S` selbst ab."""
        return bool(self.host) and self.ssh(f"touch {HERZ}", 20, still=True).returncode == 0

    def abgeben(self) -> None:
        for versuch in range(5):
            try:
                api("DELETE", f"/instances/{self.id}/", {})
                return
            except MietFehler:
                if versuch == 4:
                    raise
                time.sleep(10)

    # ---------------- SSH
    def _cmd(self) -> list[str]:
        return ["ssh", "-i", str(SSH_KEY), "-p", str(self.port), "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
                "-o", "LogLevel=ERROR", "-o", "ConnectTimeout=20", "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=6",
                "-o", "BatchMode=yes", f"root@{self.host}"]  # fmt: skip

    def ssh(self, befehl: str, zeit: int, eingabe: bytes | None = None, still: bool = False) -> subprocess.CompletedProcess:
        try:
            return subprocess.run([*self._cmd(), befehl], check=False, input=eingabe, capture_output=True, timeout=zeit)
        except subprocess.TimeoutExpired:
            if still:
                return subprocess.CompletedProcess([], 255, b"", b"Zeitlimit")
            raise MietFehler(f"Rechner {self.id}: „{befehl[:60]}“ nach {zeit} s ohne Ende") from None

    def ssh_sicher(self, befehl: str, zeit: int, eingabe: bytes | None = None) -> subprocess.CompletedProcess:
        """Wie `ssh`, aber ein Abriss der Verbindung (Code 255) zählt nicht als Scheitern: neu verbinden und noch einmal. Nur für Befehle,
        die man gefahrlos wiederholen kann (Hochladen, Nachsehen, Holen). 20.12.2026: 33 von 166 Szenen gingen so verloren."""
        for pause in (*ABRISS_PAUSEN_S, None):
            res = self.ssh(befehl, zeit, eingabe=eingabe)
            if res.returncode != 255 or pause is None:
                return res
            time.sleep(pause)
        raise AssertionError("unerreichbar")

    def auftrag(self, befehl: str, marke: str, zeit: int) -> subprocess.CompletedProcess:
        """Langer Befehl, der am Ende seinen Code in die Datei `marke` schreibt. Reißt die Verbindung, rechnet der Rechner weiter: neu
        verbinden und auf die Marke warten, statt das bezahlte Ergebnis zu verwerfen (und den Platz doppelt zu belegen).
        Die Ausgabe des Befehls geht auf dem Rechner in eine Datei und kommt erst am Ende zurück (stdout und stderr zusammen): Hinge sie an
        der Leitung, schriebe der Befehl nach einem Abriss ins Leere und endete deshalb mit Fehler, obwohl alles fertig ist (31.12.2026,
        YouTube: zwei Feinprüfungen fertig gerechnet und als gescheitert gemeldet, Code 120, leere Meldung)."""
        # je Auftrag eine eigene Marke: eine liegen gebliebene vom vorigen Paket dieses Platzes darf nie für dieses gelten
        m, ende = shlex.quote(f"{marke}_{uuid.uuid4().hex[:10]}"), time.time() + zeit
        start = f"rm -f {m}; touch {m}.an; ( {befehl} ) > {m}.aus 2>&1 < /dev/null; c=$?; echo $c > {m}; cat {m}.aus; exit $c"
        res = self.ssh(start, zeit)
        fehl = 0
        while res.returncode == 255 and time.time() < ende and fehl <= len(ABRISS_PAUSEN_S):
            time.sleep(ABRISS_PAUSEN_S[min(fehl, len(ABRISS_PAUSEN_S) - 1)])
            # 97 = nie angekommen, 98 = rechnet noch
            s = self.ssh(f"for i in $(seq 1 20); do [ -f {m} ] && {{ cat {m}.aus; exit $(cat {m}); }}; [ -f {m}.an ] || exit 97; sleep 2; done; exit 98",
                         90, still=True)  # fmt: skip
            if s.returncode == 97:
                res = self.ssh(start, max(1, int(ende - time.time())))
                fehl += 1
            elif s.returncode == 255:
                fehl += 1
            elif s.returncode != 98:
                res = s
            else:
                fehl = 0
        if res.returncode != 255:
            self.ssh(f"rm -f {m} {m}.an {m}.aus", 30, still=True)
        return res

    def hoch(self, dateien: dict[str, Path | bytes], zeit: int = 1800) -> None:
        if not dateien:
            return
        puffer = io.BytesIO()
        with tarfile.open(fileobj=puffer, mode="w:gz", compresslevel=1) as tar:
            for ziel, quelle in dateien.items():
                daten = quelle if isinstance(quelle, bytes) else Path(quelle).read_bytes()
                info = tarfile.TarInfo(ziel.lstrip("/"))
                info.size, info.mode = len(daten), 0o644
                tar.addfile(info, io.BytesIO(daten))
        # Erst ganz ankommen, dann auspacken, je Versuch in eine eigene Datei: der Rest eines abgerissenen Versuchs darf nie etwas
        # überschreiben (20.12.2026, q062: „pickle data was truncated“)
        daten = puffer.getvalue()
        r = self.ssh_sicher(f"t=/tmp/mw_hoch_$$; cat > $t; [ $(wc -c < $t) -eq {len(daten)} ] && tar -xzf $t -C /; c=$?; rm -f $t; exit $c", zeit, eingabe=daten)
        if r.returncode != 0:
            raise MietFehler(f"Hochladen auf {self.id} gescheitert: {r.stderr.decode(errors='replace')[-300:]}")

    def hoch_gross(self, ziel: str, quelle: Path, zeit: int = 3600) -> None:
        """Eine große Datei hochladen und nach einem Abriss dort weitermachen, wo sie steht. Jeder Versuch schreibt an seine eigene Stelle
        (`dd seek`): ein Nachzügler eines abgerissenen Versuchs schreibt höchstens dieselben Bytes noch einmal. Am Ende zählt die Prüfsumme."""
        with open(quelle, "rb") as f:
            h = hashlib.sha256()
            while b := f.read(1 << 20):
                h.update(b)
        soll, groesse = h.hexdigest(), quelle.stat().st_size
        teil, block = shlex.quote(f"{ziel}.teil_{soll[:12]}"), 1 << 20
        fehl, vorher = 0, -1
        while True:
            s = self.ssh_sicher(f"mkdir -p {shlex.quote(str(Path(ziel).parent))}; wc -c < {teil} 2>/dev/null || echo 0", 60)
            da = int(s.stdout.decode(errors="replace").strip() or 0) if s.returncode == 0 else 0
            if da >= groesse:
                break
            fehl = 0 if da > vorher else fehl + 1
            if fehl > len(ABRISS_PAUSEN_S) + 1:
                raise MietFehler(f"Hochladen von {quelle.name} auf {self.id} kommt nicht voran ({da / 1e6:.0f} von {groesse / 1e6:.0f} MB)")
            if vorher >= 0:
                time.sleep(ABRISS_PAUSEN_S[min(fehl, len(ABRISS_PAUSEN_S) - 1)])
            vorher, ab = da, da // block
            with open(quelle, "rb") as f:
                f.seek(ab * block)
                try:
                    subprocess.run([*self._cmd(), f"dd of={teil} bs={block} seek={ab} conv=notrunc 2>/dev/null"], check=False, stdin=f, capture_output=True, timeout=zeit)
                except subprocess.TimeoutExpired:
                    raise MietFehler(f"Hochladen von {quelle.name} auf {self.id} nach {zeit} s ohne Ende") from None
        p = self.ssh_sicher(f"(sha256sum {teil} 2>/dev/null || shasum -a 256 {teil}) | cut -d' ' -f1", 600).stdout.decode(errors="replace").strip()
        if p != soll:
            self.ssh_sicher(f"rm -f {teil}", 60)
            raise MietFehler(f"Hochladen von {quelle.name} auf {self.id}: Prüfsumme stimmt nicht")
        self.ssh_sicher(f"[ -f {teil} ] && mv -f {teil} {shlex.quote(ziel)}; [ -f {shlex.quote(ziel)} ]", 60)

    def abgleichen(self, dateien: dict[str, Path]) -> int:
        """Nur hochladen, was auf dem Rechner fehlt oder eine andere Größe hat (Puppen, Teile, Code je Projekt). Liefert Bytes."""
        if not dateien:
            return 0
        pfade = " ".join(shlex.quote(p) for p in dateien)
        r = self.ssh_sicher(f"for f in {pfade}; do [ -f \"$f\" ] && stat -c '%s %n' \"$f\"; done; true", 120)
        da = {}
        for zeile in r.stdout.decode(errors="replace").splitlines():
            groesse, _, pfad = zeile.partition(" ")
            if groesse.isdigit():
                da[pfad] = int(groesse)
        fehlt = {z: q for z, q in dateien.items() if da.get(z) != q.stat().st_size}
        paket, voll = {}, 0
        for z, q in fehlt.items():
            n = q.stat().st_size
            if n > PAKET_B:
                self.hoch_gross(z, q)
                continue
            if paket and (voll + n > PAKET_B or len(paket) >= 40):
                self.hoch(paket)
                paket, voll = {}, 0
            paket[z], voll = q, voll + n
        self.hoch(paket)
        return sum(q.stat().st_size for q in fehlt.values())

    def holen(self, pfad: str, zeit: int = 900) -> bytes:
        r = self.ssh_sicher(f"cat {shlex.quote(pfad)}", zeit)
        if r.returncode != 0:
            raise MietFehler(f"Holen von {pfad} gescheitert: {r.stderr.decode(errors='replace')[-300:]}")
        return r.stdout

    def holen_datei(self, pfad: str, ziel: Path, zeit: int = 3600) -> Path:
        """Große Dateien (fertiges Video) direkt in eine Datei streamen, nicht in den Speicher. Nach einem Abriss geht es dort weiter, wo es
        aufhörte, auch über mehrere Aufrufe (solange auf dem Rechner dieselbe Datei liegt: Größe und Änderungszeit). Aufgegeben wird erst, wenn
        mehrmals nacheinander nichts mehr ankommt."""
        teil, merk = ziel.with_suffix(ziel.suffix + ".teil"), ziel.with_suffix(ziel.suffix + ".teil.txt")
        s = self.ssh_sicher(f"stat -c '%s %Y' {shlex.quote(pfad)} 2>/dev/null || stat -f '%z %m' {shlex.quote(pfad)}", 60)
        kennung = s.stdout.decode(errors="replace").strip() if s.returncode == 0 else ""
        soll = int(kennung.split()[0]) if kennung[:1].isdigit() else None
        if not kennung or not merk.exists() or merk.read_text(encoding="utf-8") != f"{pfad} {kennung}":
            teil.unlink(missing_ok=True)
        merk.write_text(f"{pfad} {kennung}", encoding="utf-8")
        fehl = 0
        while True:
            da = teil.stat().st_size if teil.exists() else 0
            with open(teil, "ab") as f:
                try:
                    r = subprocess.run([*self._cmd(), f"tail -c +{da + 1} {shlex.quote(pfad)}"], check=False, stdout=f, stderr=subprocess.PIPE, timeout=zeit)
                except subprocess.TimeoutExpired:
                    raise MietFehler(f"Holen von {pfad} nach {zeit} s ohne Ende") from None
            jetzt = teil.stat().st_size
            ganz = jetzt == soll if soll is not None else r.returncode == 0
            if ganz or r.returncode not in (0, 255):
                break
            fehl = 0 if jetzt > da else fehl + 1
            if fehl > len(ABRISS_PAUSEN_S) or (soll is not None and jetzt > soll):
                break
            time.sleep(ABRISS_PAUSEN_S[max(0, fehl - 1)])
        if not ganz:
            if r.returncode not in (0, 255) or (soll is not None and jetzt > soll):  # Datei fehlt oder passt nicht: nichts zum Fortsetzen
                teil.unlink(missing_ok=True)
                merk.unlink(missing_ok=True)
            raise MietFehler(f"Holen von {pfad} gescheitert ({jetzt / 1e6:.0f} MB da): {r.stderr.decode(errors='replace')[-300:]}")
        teil.replace(ziel)
        merk.unlink(missing_ok=True)
        return ziel

