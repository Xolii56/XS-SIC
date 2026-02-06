# src/engine/audio_devices.py
from __future__ import annotations

import re
from typing import Dict, List

import sounddevice as sd

SUFFIX_RE = re.compile(r"\s*\((WASAPI|MME|WDM-KS|DirectSound|DS)\)\s*$", re.IGNORECASE)

# Basura típica que no debería salir en "lista lógica"
BLOCK_PATTERNS = [
    r"asignador de sonido microsoft",
    r"controlador primario",
    r"mezcla estéreo",
    r"stereo mix",
    r"línea de entrada",
    r"line in",
    r"steam streaming",
    r"waveavercapture",
    r"\bwave\b",
    r"input\s*\(\s*\)",
    r"hands[- ]free",
    r"hf audio",
]

# Virtuales útiles (permitimos con toggle)
VIRTUAL_PATTERNS = [
    r"virtual microphone",
    r"avermedia",
    r"voicemeeter",
    r"obs",
]

# Hints de "micro normal"
PREFERRED_HINTS = [
    r"micrófono",
    r"microfono",
    r"hyperx",
    r"logitech",
    r"quadcast",
    r"streamcam",
    r"realtek",
]


def _clean_name(name: str) -> str:
    name = name.strip()
    name = SUFFIX_RE.sub("", name).strip()
    return name


def _matches_any(text: str, patterns) -> bool:
    t = text.lower()
    return any(re.search(p, t) for p in patterns)


def _is_virtual(name: str) -> bool:
    return _matches_any(name, VIRTUAL_PATTERNS)


def _score(name: str) -> int:
    """
    Score alto = mejor candidato para lista simple.
    """
    t = name.lower()
    s = 0
    if _matches_any(t, PREFERRED_HINTS):
        s += 50
    if _is_virtual(t):
        s += 5  # virtuales útiles, pero no por encima de un micro físico bueno
    if _matches_any(t, BLOCK_PATTERNS):
        s -= 200
    return s


def list_input_devices_simple(show_virtual: bool = True) -> List[Dict]:
    """
    Lista "tipo Discord": sin duplicados por API y filtrada (sin basura).
    Devuelve dicts: {index, name, ch, sr, is_virtual}
    """
    devs = sd.query_devices()
    candidates: List[Dict] = []

    for idx, d in enumerate(devs):
        if int(d.get("max_input_channels", 0)) <= 0:
            continue

        raw = str(d.get("name", f"Device {idx}"))
        cn = _clean_name(raw)

        if _matches_any(cn, BLOCK_PATTERNS):
            continue

        virt = _is_virtual(cn)
        if (not show_virtual) and virt:
            continue

        candidates.append({
            "index": idx,
            "name": cn,
            "ch": int(d.get("max_input_channels", 0)),
            "sr": int(float(d.get("default_samplerate", 0) or 0)),
            "is_virtual": virt,
            "score": _score(cn),
        })

    # Agrupar por nombre limpio (por si aún quedan duplicados)
    groups = {}
    for c in candidates:
        groups.setdefault(c["name"].lower(), []).append(c)

    chosen = []
    for _, arr in groups.items():
        arr.sort(key=lambda x: (-x["score"], -x["ch"], x["index"]))
        chosen.append(arr[0])

    # Orden final: mejores arriba, nombre como desempate
    chosen.sort(key=lambda x: (-x["score"], x["name"].lower()))
    for c in chosen:
        c.pop("score", None)
    return chosen


def list_input_devices_advanced() -> List[Dict]:
    """
    Lista raw (pero solo inputs). Devuelve dicts: {index, name, ch, sr}
    """
    devs = sd.query_devices()
    out: List[Dict] = []
    for idx, d in enumerate(devs):
        if int(d.get("max_input_channels", 0)) <= 0:
            continue
        out.append({
            "index": idx,
            "name": str(d.get("name", f"Device {idx}")),
            "ch": int(d.get("max_input_channels", 0)),
            "sr": int(float(d.get("default_samplerate", 0) or 0)),
        })
    return out
