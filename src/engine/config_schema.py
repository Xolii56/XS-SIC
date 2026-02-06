# src/engine/config_schema.py
import json
from typing import Any, Dict

DEFAULT_CFG: Dict[str, Any] = {
    "activation": {
        "mode": "ptt",          # "ptt" | "wake"
        "ptt_source": "keyboard",   # "keyboard" | "joystick"
        "ptt_key": "f9",
        "ptt_joystick": {"device_index": 0, "button_index": 0},
        "wake_words": ["asistente"],
        "wake": {
            "armed_timeout_s": 6.0,
            "silence_to_finalize_s": 1.1,
            "min_listen_after_wake_s": 1.2,
            "require_speech_after_wake": True
        }
    },
    "audio": {
        "vosk_model_path": "vosk-model-small-es-0.42",
        "input_device": None
    },
    "feedback": {
        "beep_enabled": True,
        "beep_freq_hz": 1200,
        "beep_duration_ms": 120
    },

    # ✅ NUEVO: backend de salida
    "output": {
        "backend": "keyboard",   # "keyboard" | "vjoy" | "both"
        "vjoy": {
            "device_id": 1,
            "button_tap_ms": 80
        }
    },

    "commands": []
}


def _deep_merge(dst: Dict[str, Any], src: Dict[str, Any]) -> Dict[str, Any]:
    for k, v in src.items():
        if k not in dst:
            dst[k] = v
        else:
            if isinstance(v, dict) and isinstance(dst[k], dict):
                _deep_merge(dst[k], v)
    return dst


def load_config(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    if not isinstance(cfg, dict):
        cfg = {}

    _deep_merge(cfg, DEFAULT_CFG)

    # sanity activation
    act = cfg.get("activation", {})
    if act.get("mode") not in ("ptt", "wake"):
        act["mode"] = "ptt"
    if act.get("ptt_source") not in ("keyboard", "joystick"):
        act["ptt_source"] = "keyboard"
    pj = act.get("ptt_joystick")
    if not isinstance(pj, dict):
        act["ptt_joystick"] = {"device_index": 0, "button_index": 0}
    else:
        pj.setdefault("device_index", 0)
        pj.setdefault("button_index", 0)
    cfg["activation"] = act

    # sanity output
    out = cfg.get("output", {})
    if not isinstance(out, dict):
        out = {}
    backend = str(out.get("backend", "keyboard")).lower()
    if backend not in ("keyboard", "vjoy", "both"):
        backend = "keyboard"
    out["backend"] = backend
    vj = out.get("vjoy", {})
    if not isinstance(vj, dict):
        vj = {}
    vj.setdefault("device_id", 1)
    vj.setdefault("button_tap_ms", 80)
    out["vjoy"] = vj
    cfg["output"] = out

    if not isinstance(cfg.get("commands", []), list):
        cfg["commands"] = []

    return cfg


def save_config(path: str, cfg: Dict[str, Any]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
