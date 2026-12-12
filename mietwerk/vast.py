"""Vast.ai: Schlüssel, Schnittstelle, Angebote, ein gemieteter Rechner (Herkunft: `vastwerk.py` der YouTube-Kopie, 13.12.2026,
mit den Messungen beider Projekte: tmux aus, Rechner in der Nähe, moderne Karten, Parallel-Render, verworfene Rechner mit Grund).

Der Mac rendert nie: er schickt nur Dateien und holt Ergebnisse. Schlüssel nie ausgeben."""

from __future__ import annotations

import hashlib
import io
import os
import shlex
import subprocess
import tarfile
import time
from pathlib import Path

import requests

API = "https://console.vast.ai/api/v0"
WURZEL = Path(__file__).resolve().parents[1]
SSH_KEY = Path.home() / ".ssh/vast_mietwerk"
REGISTRY = "ghcr.io/chatterbotfreakogf/mietwerk"
# 13.12. gemessen: Upload vom Mac nach Vietnam 0,45 Mbit/s, nach Frankreich 119 Mbit/s → Rechner in der Nähe
NAH = {"DE", "AT", "CH", "NL", "BE", "LU", "FR", "DK", "PL", "CZ", "SK", "HU", "SI", "HR", "IT", "ES", "PT", "SE", "NO", "FI", "EE", "LV", "LT", "IE", "GB", "RO", "BG", "GR", "RS", "MK", "AL", "BA", "ME", "IS"}
HOECHSTPREIS = float(os.environ.get("MIETWERK_HOECHSTPREIS", "0.45"))  # $/h je Rechner
KERNE_JE_PLATZ = int(os.environ.get("MIETWERK_KERNE_JE_PLATZ", "4"))  # eine Szene mit 1 Browser (13.12.: mit 2 Browsern hingen große Szenen, Reels q016); schwere Szenen: mehr
STARTFRIST_S = 600


class MietFehler(RuntimeError):
    pass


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
def angebote(min_kerne: int = 16, welt: bool = False) -> list[dict]:
    """Moderne Karten (ab RTX 30, `compute_cap` ≥ 8.6; Tesla P4 war 13.12. viermal langsamer), zuverlässig, schnelles Netz,
    nach Preis je Kern (Engpass ist der Aufbau im Browser)."""
    q = {"verified": {"eq": True}, "external": {"eq": False}, "rentable": {"eq": True}, "rented": {"eq": False},
         "num_gpus": {"eq": 1}, "reliability2": {"gte": 0.98}, "cpu_cores_effective": {"gte": min_kerne}, "cpu_ram": {"gte": 31000},
         "gpu_ram": {"gte": 7500}, "compute_cap": {"gte": 860}, "inet_down": {"gte": 300}, "inet_up": {"gte": 200},
         "disk_space": {"gte": 40}, "inet_up_cost": {"lte": 0.02}, "inet_down_cost": {"lte": 0.02}, "dph_total": {"lte": HOECHSTPREIS},
         "order": [["dph_total", "asc"]], "type": "on-demand", "limit": 400, "allocated_storage": 40}  # fmt: skip
    aus = []
    for o in api("POST", "/bundles/", q, oeffentlich=True).get("offers", []):
        land = (o.get("geolocation") or "").strip()[-2:]
        if land == "CN" or (not welt and land not in NAH):
            continue
        o["preis"] = float(o["dph_total"])
        aus.append(o)
    aus.sort(key=lambda o: o["preis"] / max(o["cpu_cores_effective"], 1))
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
                 storage_h: float = 0.0):  # fmt: skip
        self.id, self.name, self.preis, self.kerne, self.gpu_ram_mb = id_, name, preis, kerne, gpu_ram_mb
        self.host, self.port, self.storage_h = host, port, storage_h
        self.plaetze = plaetze(kerne, gpu_ram_mb)

    def daten(self) -> dict:
        return {"id": self.id, "name": self.name, "preis": self.preis, "kerne": self.kerne, "gpu_ram_mb": self.gpu_ram_mb,
                "host": self.host, "port": self.port, "storage_h": self.storage_h}  # fmt: skip

    @classmethod
    def aus_daten(cls, d: dict) -> Rechner:
        return cls(d["id"], d["name"], d["preis"], d["kerne"], d["gpu_ram_mb"], d.get("host", ""), d.get("port", 0), d.get("storage_h", 0.0))

    @classmethod
    def mieten(cls, o: dict, marke: str, pub: str) -> Rechner:
        name = f"{o['gpu_name']}·{int(o['cpu_cores_effective'])}K·{(o.get('geolocation') or '?')[-2:]}"
        anfrage = {"client_id": "me", "image": abbild(), "disk": 40, "label": marke, "runtype": "ssh_direc ssh_proxy",
                   "env": {"NVIDIA_DRIVER_CAPABILITIES": "all"},
                   "onstart": f"touch /root/.no_auto_tmux; mkdir -p /root/.ssh && echo {shlex.quote(pub)} >> /root/.ssh/authorized_keys"}  # fmt: skip
        r = api("PUT", f"/asks/{o['id']}/", anfrage)
        if not r.get("success") or not r.get("new_contract"):
            raise MietFehler(f"Miete abgelehnt: {str(r)[:200]}")
        storage_h = float(o.get("storage_cost") or 0) * 40 / 730  # $/GB/Monat × 40 GB → $/h, auch gestoppt
        return cls(int(r["new_contract"]), name, o["preis"], o["cpu_cores_effective"], o["gpu_ram"], storage_h=storage_h)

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
            elif i.get("actual_status") in ("exited", "offline") and i.get("intended_status") == "running" and time.time() > ende - frist + 120:
                raise MietFehler(f"startet nicht ({i.get('actual_status')}, {str(i.get('status_msg'))[:160]})")
            time.sleep(8)
        raise MietFehler(f"nach {frist} s nicht erreichbar")

    def stoppen(self) -> None:
        api("PUT", f"/instances/{self.id}/", {"state": "stopped"})

    def wecken(self) -> None:
        api("PUT", f"/instances/{self.id}/", {"state": "running"})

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
        r = self.ssh("tar -xzf - -C /", zeit, eingabe=puffer.getvalue())
        if r.returncode != 0:
            raise MietFehler(f"Hochladen auf {self.id} gescheitert: {r.stderr.decode(errors='replace')[-300:]}")

    def abgleichen(self, dateien: dict[str, Path]) -> int:
        """Nur hochladen, was auf dem Rechner fehlt oder eine andere Größe hat (Puppen, Teile, Code je Projekt). Liefert Bytes."""
        if not dateien:
            return 0
        pfade = " ".join(shlex.quote(p) for p in dateien)
        r = self.ssh(f"for f in {pfade}; do [ -f \"$f\" ] && stat -c '%s %n' \"$f\"; done; true", 120)
        da = {}
        for zeile in r.stdout.decode(errors="replace").splitlines():
            groesse, _, pfad = zeile.partition(" ")
            if groesse.isdigit():
                da[pfad] = int(groesse)
        fehlt = {z: q for z, q in dateien.items() if da.get(z) != q.stat().st_size}
        namen = list(fehlt)
        for i in range(0, len(namen), 40):
            self.hoch({z: fehlt[z] for z in namen[i : i + 40]})
        return sum(q.stat().st_size for q in fehlt.values())

    def holen(self, pfad: str, zeit: int = 900) -> bytes:
        r = self.ssh(f"cat {shlex.quote(pfad)}", zeit)
        if r.returncode != 0:
            raise MietFehler(f"Holen von {pfad} gescheitert: {r.stderr.decode(errors='replace')[-300:]}")
        return r.stdout

    def holen_datei(self, pfad: str, ziel: Path, zeit: int = 3600) -> Path:
        """Große Dateien (fertiges Video) direkt in eine Datei streamen, nicht in den Speicher."""
        teil = ziel.with_suffix(ziel.suffix + ".teil")
        with open(teil, "wb") as f:
            try:
                r = subprocess.run([*self._cmd(), f"cat {shlex.quote(pfad)}"], check=False, stdout=f, stderr=subprocess.PIPE, timeout=zeit)
            except subprocess.TimeoutExpired:
                raise MietFehler(f"Holen von {pfad} nach {zeit} s ohne Ende") from None
        if r.returncode != 0:
            teil.unlink(missing_ok=True)
            raise MietFehler(f"Holen von {pfad} gescheitert: {r.stderr.decode(errors='replace')[-300:]}")
        teil.replace(ziel)
        return ziel

