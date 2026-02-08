# src/engine/executor.py
from __future__ import annotations

import time
from typing import Any, Dict

import keyboard

from src.engine.vjoy_driver import get_vjoy


def _sleep_ms(ms: int) -> None:
    time.sleep(max(0.0, int(ms) / 1000.0))


# -------------------------
# Keyboard backend (legacy)
# -------------------------
def _exec_keyboard(action: Dict[str, Any]) -> None:
    at = action.get("type")

    if at == "key_combo":
        combo = action.get("combo")
        if not isinstance(combo, str) or not combo.strip():
            raise ValueError("key_combo requiere 'combo'")
        keyboard.send(combo)

    elif at == "key_hold":
        key = action.get("key")
        ms = int(action.get("ms", 2000))
        if not isinstance(key, str) or not key.strip():
            raise ValueError("key_hold requiere 'key'")
        keyboard.press(key)
        _sleep_ms(ms)
        keyboard.release(key)

    elif at == "key_tap":
        key = action.get("key")
        ms = int(action.get("ms", 60))
        if not isinstance(key, str) or not key.strip():
            raise ValueError("key_tap requiere 'key'")
        keyboard.press(key)
        _sleep_ms(ms)
        keyboard.release(key)

    else:
        raise ValueError(f"Tipo de action keyboard no soportado: {at}")


# -------------------------
# vJoy backend
# -------------------------
def _exec_vjoy(action: Dict[str, Any], vjoy_cfg: Dict[str, Any]) -> None:
    dev_id = int(vjoy_cfg.get("device_id", 1))
    vj = get_vjoy(dev_id)

    at = action.get("type")

    if at == "vjoy_button":
        button = int(action.get("button"))
        mode = str(action.get("mode", "tap")).lower()

        if mode == "tap":
            tap_ms = int(action.get("tap_ms", vjoy_cfg.get("button_tap_ms", 80)))
            vj.button_tap(button, tap_ms=tap_ms)

        elif mode == "double":
            tap_ms = int(action.get("tap_ms", vjoy_cfg.get("button_tap_ms", 60)))
            gap_ms = int(action.get("gap_ms", 60))
            vj.button_double_tap(button, tap_ms=tap_ms, gap_ms=gap_ms)

        elif mode == "hold":
            hold_ms = int(action.get("hold_ms", 2000))
            vj.button_hold(button, hold_ms=hold_ms)

        else:
            raise ValueError(f"Modo vjoy_button inválido: {mode}")

    elif at == "vjoy_axis":
        axis = str(action.get("axis", "x")).lower()
        mode = str(action.get("mode", "set_percent")).lower()

        # OJO IMPORTANTE:
        # - El motor (voice_engine) ya resuelve from_param -> percent/value.
        # - Aquí NO pedimos params, solo ejecutamos lo que venga en action.

        if mode == "set_raw":
            if "value" not in action:
                raise ValueError("vjoy_axis set_raw requiere 'value'")
            value = int(action.get("value"))
            vj.axis_set_raw(axis, value)

        elif mode == "set_percent":
            # Aceptamos percent siempre que venga (aunque exista from_param)
            if "percent" not in action:
                raise ValueError("vjoy_axis set_percent requiere 'percent' (el motor debe inyectarlo si es dinámico)")
            percent = float(action.get("percent"))
            vj.axis_set_percent(axis, percent)

        elif mode == "inc_percent":
            if "delta_percent" not in action:
                raise ValueError("vjoy_axis inc_percent requiere 'delta_percent'")
            delta = float(action.get("delta_percent"))
            vj.axis_inc_percent(axis, delta)

        else:
            raise ValueError(f"Modo vjoy_axis inválido: {mode}")

    elif at == "vjoy_reset":
        vj.reset_all()

    else:
        raise ValueError(f"Tipo de action vJoy no soportado: {at}")


def execute_action(action: Dict[str, Any], cfg: Dict[str, Any]) -> None:
    """
    Ejecuta según cfg["output"]["backend"]:
      - "keyboard"
      - "vjoy"
      - "both"
    """
    out = cfg.get("output", {}) or {}
    backend = str(out.get("backend", "keyboard")).lower()
    vjoy_cfg = out.get("vjoy", {}) or {}

    if backend == "keyboard":
        _exec_keyboard(action)
    elif backend == "vjoy":
        _exec_vjoy(action, vjoy_cfg)
    elif backend == "both":
        try:
            _exec_keyboard(action)
        except Exception:
            pass
        _exec_vjoy(action, vjoy_cfg)
    else:
        raise ValueError(f"Output backend inválido: {backend}")
