# src/engine/vjoy_driver.py
from __future__ import annotations

import threading
import time
from typing import Optional

try:
    from pyvjoystick import vjoy  # type: ignore
    HAS_PYVJOYSTICK = True
except Exception:
    vjoy = None
    HAS_PYVJOYSTICK = False


def _clamp(v: int, lo: int, hi: int) -> int:
    return lo if v < lo else hi if v > hi else v


# 5 ejes "slider" recomendados -> ejes estándar para compatibilidad
_AXIS_MAP = {
    "x": lambda: vjoy.HID_USAGE.X,
    "y": lambda: vjoy.HID_USAGE.Y,
    "z": lambda: vjoy.HID_USAGE.Z,
    "rx": lambda: vjoy.HID_USAGE.RX,
    "ry": lambda: vjoy.HID_USAGE.RY,
    # por si más adelante:
    "rz": lambda: vjoy.HID_USAGE.RZ,
}


class VJoyDriver:
    """
    Driver vJoy usando pyvjoystick:
      - botones (tap/doble/hold)
      - ejes (set raw / set percent / inc percent)
    """
    def __init__(self, device_id: int = 1):
        if not HAS_PYVJOYSTICK:
            raise RuntimeError("pyvjoystick no está instalado. Instala con: python -m pip install pyvjoystick")
        assert vjoy is not None

        self.device_id = int(device_id)
        self._lock = threading.Lock()
        self._j = vjoy.VJoyDevice(self.device_id)

        # En los ejemplos de pyvjoystick usan 0x1..0x8000 para eje X. :contentReference[oaicite:1]{index=1}
        self.axis_min = 0x1
        self.axis_max = 0x8000  # 32768

        self._axis_state = {k: int((self.axis_min + self.axis_max) // 2) for k in _AXIS_MAP.keys()}

    def reset_all(self) -> None:
        with self._lock:
            # reset general (incluye axes/buttons/povs) si está disponible
            try:
                self._j.reset()
            except Exception:
                pass

            # asegura botones 1..64 off (por si reset no aplica como esperamos)
            for b in range(1, 65):
                try:
                    self._j.set_button(b, 0)
                except Exception:
                    pass

            # centra ejes que usemos
            mid = int((self.axis_min + self.axis_max) // 2)
            for ax in list(self._axis_state.keys()):
                try:
                    self._set_axis_raw(ax, mid)
                    self._axis_state[ax] = mid
                except Exception:
                    pass

    def button_tap(self, button: int, tap_ms: int = 80) -> None:
        b = int(button)
        with self._lock:
            self._j.set_button(b, 1)
        time.sleep(max(0.01, tap_ms / 1000.0))
        with self._lock:
            self._j.set_button(b, 0)

    def button_double_tap(self, button: int, tap_ms: int = 60, gap_ms: int = 60) -> None:
        self.button_tap(button, tap_ms=tap_ms)
        time.sleep(max(0.01, gap_ms / 1000.0))
        self.button_tap(button, tap_ms=tap_ms)

    def button_hold(self, button: int, hold_ms: int = 2000) -> None:
        b = int(button)
        with self._lock:
            self._j.set_button(b, 1)
        time.sleep(max(0.01, hold_ms / 1000.0))
        with self._lock:
            self._j.set_button(b, 0)

    def axis_set_raw(self, axis: str, value: int) -> None:
        ax = axis.strip().lower()
        if ax not in _AXIS_MAP:
            raise ValueError(f"Eje desconocido: {axis}. Usa: x,y,z,rx,ry (o rz).")

        v = _clamp(int(value), self.axis_min, self.axis_max)
        with self._lock:
            self._set_axis_raw(ax, v)
            self._axis_state[ax] = v

    def axis_set_percent(self, axis: str, percent: float) -> None:
        p = max(0.0, min(100.0, float(percent)))
        v = int(self.axis_min + (self.axis_max - self.axis_min) * (p / 100.0))
        self.axis_set_raw(axis, v)

    def axis_inc_percent(self, axis: str, delta_percent: float) -> None:
        ax = axis.strip().lower()
        if ax not in _AXIS_MAP:
            raise ValueError(f"Eje desconocido: {axis}. Usa: x,y,z,rx,ry (o rz).")

        cur = int(self._axis_state.get(ax, int((self.axis_min + self.axis_max) // 2)))
        delta = int((self.axis_max - self.axis_min) * (float(delta_percent) / 100.0))
        self.axis_set_raw(ax, cur + delta)

    def _set_axis_raw(self, axis: str, value: int) -> None:
        assert vjoy is not None
        hid = _AXIS_MAP[axis]()  # enum HID_USAGE
        # API pyvjoystick: set_axis(HID_USAGE.X, value) :contentReference[oaicite:2]{index=2}
        self._j.set_axis(hid, int(value))


# Singleton global
_vjoy_singleton: Optional[VJoyDriver] = None
_vjoy_singleton_id: Optional[int] = None
_vjoy_lock = threading.Lock()


def get_vjoy(device_id: int) -> VJoyDriver:
    global _vjoy_singleton, _vjoy_singleton_id
    with _vjoy_lock:
        if _vjoy_singleton is None or _vjoy_singleton_id != int(device_id):
            _vjoy_singleton = VJoyDriver(device_id=int(device_id))
            _vjoy_singleton_id = int(device_id)
        return _vjoy_singleton
