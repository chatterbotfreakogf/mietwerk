"""Läuft AUF dem gemieteten Rechner: ein Stapel Pakete mit der Render-Funktion eines Projekts.

Aufruf: `python3 /mw/arbeiter.py <modul.py> <funktion> <ein.pkl> <aus.json> <gpu 0|1>`. Das Projektmodul (z. B. `drehwerk.py`) braucht
`modal` nur für seine alten Modal-Funktionen; hier steht eine Attrappe. Das Ergebnis ist JSON (Bytes als Base64): der Mac führt nichts
von hier aus. Umgebung je Platz: HF_TMP (Arbeitsordner), HF_PUPPEN, HF_FONTS (Daten des Projekts), HYPERFRAMES_RENDER_LOCK=off."""

import base64
import importlib.util
import json
import pickle
import sys
from pathlib import Path
from unittest import mock


def um(w):
    if isinstance(w, bytes):
        return {"__b64__": base64.b64encode(w).decode("ascii")}
    if isinstance(w, dict):
        return {str(k): um(v) for k, v in w.items()}
    if isinstance(w, list | tuple):
        return [um(v) for v in w]
    return w


def main() -> None:
    modul_pfad, funktion, ein, aus, gpu = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5] == "1"
    sys.modules.setdefault("modal", mock.MagicMock())
    sys.path.insert(0, str(Path(modul_pfad).parent))
    spec = importlib.util.spec_from_file_location(Path(modul_pfad).stem, modul_pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    with open(ein, "rb") as f:
        pakete = pickle.load(f)
    erg = [getattr(modul, funktion)(p, gpu=gpu) for p in pakete]
    Path(aus + ".teil").write_text(json.dumps(um({"ergebnisse": erg}), ensure_ascii=False, default=str))
    Path(aus + ".teil").rename(aus)


if __name__ == "__main__":
    main()
